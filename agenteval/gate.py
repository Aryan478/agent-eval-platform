"""CI regression gate.

Blocks when the candidate's pass rate drops more than `max_drop` below the
baseline, or when cost per solved task grows more than `max_cost_increase`.
Always lists tasks that passed before and fail now (the regressions), since a
flat pass rate can hide one fix and one break.
"""
import json
from dataclasses import dataclass, field


@dataclass
class GateDecision:
    ok: bool
    lines: list = field(default_factory=list)
    regressions: list = field(default_factory=list)
    improvements: list = field(default_factory=list)

    def text(self):
        return "\n".join(self.lines)


def baseline_from_summary(name, s):
    return {"name": name, "n": s["n"], "solved": s["solved"], "rate": s["rate"],
            "ci_low": s["ci_low"], "ci_high": s["ci_high"],
            "cost_per_solved": s["cost_per_solved"], "task_status": s["task_status"]}


def save_baseline(path, name, s):
    with open(path, "w") as f:
        json.dump(baseline_from_summary(name, s), f, indent=2, sort_keys=True)


def load_baseline(path):
    with open(path) as f:
        return json.load(f)


def decide(cand_name, cand, base_name, base, max_drop=0.0, max_cost_increase=None):
    """cand and base are summary-like dicts (see metrics.summarize / baseline file)."""
    d = GateDecision(ok=True)
    c, b = cand["rate"], base["rate"]
    d.lines.append(f"{cand_name}: {cand['solved']}/{cand['n']} = {c:.0%} "
                   f"(95% CI {cand['ci_low']:.0%}-{cand['ci_high']:.0%})")
    d.lines.append(f"{base_name}: {base['solved']}/{base['n']} = {b:.0%} "
                   f"(95% CI {base['ci_low']:.0%}-{base['ci_high']:.0%})")
    if c < b - max_drop - 1e-9:
        d.ok = False
        d.lines.append(f"FAIL pass rate dropped {b - c:.0%} (allowed drop: {max_drop:.0%})")
    cc, bc = cand.get("cost_per_solved"), base.get("cost_per_solved")
    if max_cost_increase is not None and cc and bc and bc > 0:
        inc = cc / bc - 1
        if inc > max_cost_increase:
            d.ok = False
            d.lines.append(f"FAIL cost per solved task grew {inc:.0%} "
                           f"(allowed: {max_cost_increase:.0%})")
    ct, bt = cand["task_status"], base["task_status"]
    d.regressions = sorted(t for t in ct if bt.get(t) == "PASS" and ct[t] != "PASS")
    d.improvements = sorted(t for t in ct if bt.get(t) not in (None, "PASS") and ct[t] == "PASS")
    if d.regressions:
        d.lines.append("regressed tasks: " + ", ".join(d.regressions))
    if d.improvements:
        d.lines.append("newly solved tasks: " + ", ".join(d.improvements))
    overlap = not (cand["ci_high"] < base["ci_low"] or cand["ci_low"] > base["ci_high"])
    if overlap and c != b:
        d.lines.append("note: confidence intervals overlap, so this difference may be noise "
                       "on a benchmark this small")
    d.lines.append("RESULT: " + ("MERGE ALLOWED" if d.ok else "MERGE BLOCKED"))
    return d
