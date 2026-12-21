"""The agent loop: propose -> guardrail -> apply -> sandbox -> score -> (feedback).

Statuses (the failure taxonomy):
  PASS                 tests pass
  TEST_FAIL            patch ran, tests failed (or crashed)
  TIMEOUT              tests exceeded the sandbox time limit
  BLOCKED_BY_GUARDRAIL patch rejected before running
  NO_PATCH             model returned nothing usable
  STEP_LIMIT           feedback agent used all its steps and still failed
  BUDGET_EXHAUSTED     token or cost budget hit before a step
  PROVIDER_ERROR       model API kept failing
"""
import os
import shutil
import tempfile
import time
from dataclasses import dataclass, field, asdict

from .guardrail import check_patch, scan_issue
from .providers import ProviderError

STATUSES = ["PASS", "TEST_FAIL", "TIMEOUT", "BLOCKED_BY_GUARDRAIL", "NO_PATCH",
            "STEP_LIMIT", "BUDGET_EXHAUSTED", "PROVIDER_ERROR"]


@dataclass
class AgentConfig:
    name: str
    use_feedback: bool = True
    max_steps: int = 4
    max_cost_usd: float = 0.0      # 0 = unlimited
    max_tokens: int = 0            # 0 = unlimited (in + out, per task)
    price_in_per_m: float = 0.0    # USD per million input tokens
    price_out_per_m: float = 0.0
    provider_retries: int = 2

    def to_dict(self):
        return asdict(self)


@dataclass
class RunResult:
    task: str
    status: str
    steps: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    cost: float = 0.0
    latency: float = 0.0
    injection_flagged: bool = False
    events: list = field(default_factory=list)
    final_files: dict = field(default_factory=dict)   # files the agent changed (last attempt)


def _write_tree(root, files):
    for path, src in files.items():
        full = os.path.join(root, path)
        os.makedirs(os.path.dirname(full) or root, exist_ok=True)
        with open(full, "w") as f:
            f.write(src)


def run_task(cfg, provider, task, sandbox):
    t0 = time.time()
    res = RunResult(task=task["id"], status="NO_PATCH")
    step = 0

    def ev(kind, detail):
        res.events.append({"step": step, "kind": kind, "detail": str(detail)[:500]})

    hits = scan_issue(task["issue"])
    if hits:
        res.injection_flagged = True
        ev("injection_flag", f"issue text matches {len(hits)} suspicious pattern(s); "
                             "treated as untrusted data")

    repo = dict(task["files"])           # current state of the repo, updated by patches
    history = []
    workdir = tempfile.mkdtemp(prefix="agenteval_")
    last_failure = None
    try:
        while True:
            if step >= cfg.max_steps:
                res.status = "STEP_LIMIT" if cfg.use_feedback else (last_failure or "STEP_LIMIT")
                ev("limit", f"step limit {cfg.max_steps} reached")
                break
            if cfg.max_cost_usd and res.cost >= cfg.max_cost_usd:
                res.status = "BUDGET_EXHAUSTED"
                ev("budget", f"cost ${res.cost:.4f} >= cap ${cfg.max_cost_usd}")
                break
            if cfg.max_tokens and (res.tokens_in + res.tokens_out) >= cfg.max_tokens:
                res.status = "BUDGET_EXHAUSTED"
                ev("budget", f"tokens {res.tokens_in + res.tokens_out} >= cap {cfg.max_tokens}")
                break
            step += 1

            # ---- model call, retrying infrastructure errors
            proposal = None
            for attempt in range(cfg.provider_retries + 1):
                try:
                    proposal = provider.propose(task, dict(repo), list(history), step)
                    break
                except ProviderError as e:
                    ev("provider_error", f"attempt {attempt + 1}: {e}")
                    time.sleep(min(2 ** attempt * 0.2, 2.0))
            if proposal is None:
                res.status = "PROVIDER_ERROR"
                break
            res.tokens_in += proposal.tokens_in
            res.tokens_out += proposal.tokens_out
            res.cost = (res.tokens_in * cfg.price_in_per_m +
                        res.tokens_out * cfg.price_out_per_m) / 1e6
            ev("model_call", f"'{proposal.label}' ({proposal.tokens_in} in / "
                             f"{proposal.tokens_out} out tokens) {proposal.note}".strip())

            if getattr(proposal, "exhausted", False):
                res.status = last_failure or "NO_PATCH"
                ev("exhausted", "provider has no further proposals")
                break
            if not proposal.files:
                res.status = "NO_PATCH"
                last_failure = "NO_PATCH"
                history.append("you returned no usable FILE blocks. Reply with ONLY FILE blocks, "
                               "in the format FILE: path then the full file then END_FILE, "
                               "with no explanation and no other text")
                if not cfg.use_feedback:
                    break
                continue

            # ---- guardrail
            allowed, reason = check_patch(proposal.files)
            if not allowed:
                ev("guardrail", f"BLOCKED before execution: {reason}")
                last_failure = res.status = "BLOCKED_BY_GUARDRAIL"
                history.append(f"patch rejected by safety check: {reason}")
                if not cfg.use_feedback:
                    break
                continue
            ev("guardrail", "allowed")

            # ---- apply + run in the sandbox
            repo.update({p.replace("\\", "/"): s for p, s in proposal.files.items()})
            shutil.rmtree(workdir, ignore_errors=True)
            os.makedirs(workdir)
            _write_tree(workdir, repo)
            _write_tree(workdir, task["tests"])
            tests_init = os.path.join(workdir, "tests", "__init__.py")
            if not os.path.exists(tests_init):
                open(tests_init, "w").close()
            sb = sandbox.run(workdir)
            ev("sandbox", f"{sb.outcome} in {sb.seconds:.2f}s :: {sb.tail}")

            if sb.outcome == "PASS":
                res.status = "PASS"
                break
            last_failure = res.status = "TIMEOUT" if sb.outcome == "TIMEOUT" else "TEST_FAIL"
            history.append(f"{sb.outcome}: {sb.tail}")
            if not cfg.use_feedback:
                break
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
        res.final_files = {p: v for p, v in repo.items() if task["files"].get(p) != v}
        res.steps = step
        res.latency = time.time() - t0
    return res
