import contextlib
import os
import tempfile
import unittest

from agenteval.agent import AgentConfig, run_task
from agenteval.gate import decide, load_baseline, save_baseline
from agenteval.metrics import summarize
from agenteval.providers import Proposal, ProviderError
from agenteval.runner import run_experiment
from agenteval.sandbox import DockerSandbox, SubprocessSandbox
from agenteval.store import Store
from agenteval.tasks import load_tasks, validate_schema
from agenteval.cli import _run_tests_on

@contextlib.contextmanager
def temp_store():
    """A store in a temp dir. The connection is closed BEFORE the dir is deleted,
    because Windows refuses to delete a file that is still open."""
    with tempfile.TemporaryDirectory() as d:
        store = Store(os.path.join(d, "r.db"))
        try:
            yield d, store
        finally:
            store.close()


TASKS = {t["id"]: t for t in load_tasks()}
SANDBOX = SubprocessSandbox(timeout=3.0)


class BenchmarkValidityTests(unittest.TestCase):
    """A benchmark is only as trustworthy as its tasks."""

    def test_every_buggy_repo_fails_its_tests(self):
        for t in TASKS.values():
            self.assertNotEqual(_run_tests_on(t, {}, SANDBOX).outcome, "PASS", t["id"])

    def test_scripted_candidates_match_declared_solvability(self):
        for t in TASKS.values():
            outcomes = [_run_tests_on(t, c["files"], SANDBOX).outcome for c in t["candidates"]]
            self.assertEqual("PASS" in outcomes, not t["expect_unsolvable"], t["id"])

    def test_task_ids_unique_and_schema(self):
        self.assertEqual(len(TASKS), len(load_tasks()))
        with self.assertRaises(ValueError):
            validate_schema({"id": "x", "issue": "y"})


class SandboxTests(unittest.TestCase):
    def test_infinite_loop_is_killed(self):
        r = _run_tests_on(TASKS["bsearch-hangs"], {}, SubprocessSandbox(timeout=1.0))
        self.assertEqual(r.outcome, "TIMEOUT")
        self.assertLess(r.seconds, 3.0)

    def test_env_is_cleared(self):
        t = {"files": {"m.py": "x = 1\n"}, "tests": {"tests/test_env.py": (
            "import os, unittest\nclass T(unittest.TestCase):\n"
            "    def test(self): self.assertNotIn('HOME', os.environ)\n")}}
        os.environ["HOME"] = os.environ.get("HOME", "/root")
        self.assertEqual(_run_tests_on(t, {}, SANDBOX).outcome, "PASS")

    @unittest.skipUnless(DockerSandbox.available(), "Docker daemon not available")
    def test_docker_sandbox_runs_and_blocks_network(self):
        sb = DockerSandbox(timeout=60)
        t = TASKS["sum-off-by-one"]
        self.assertEqual(_run_tests_on(t, t["candidates"][1]["files"], sb).outcome, "PASS")


@unittest.skipIf(os.name != "posix", "POSIX file permissions only (Windows ignores chmod)")
class DockerPermissionTests(unittest.TestCase):
    def test_workdir_made_readable_for_other_users(self):
        from agenteval.sandbox import _make_readable
        d = tempfile.mkdtemp()  # created 0700
        self.addCleanup(__import__("shutil").rmtree, d, True)
        with open(os.path.join(d, "f.py"), "w") as f:
            f.write("x = 1\n")
        os.chmod(os.path.join(d, "f.py"), 0o600)
        _make_readable(d)
        self.assertEqual(os.stat(d).st_mode & 0o777, 0o755)
        self.assertEqual(os.stat(os.path.join(d, "f.py")).st_mode & 0o777, 0o644)


class AgentLoopTests(unittest.TestCase):
    def cfg(self, **kw):
        return AgentConfig(name="t", **kw)

    class Fixed:
        """Provider returning a fixed list of proposals."""
        def __init__(self, proposals):
            self.proposals, self.calls = proposals, 0

        def propose(self, task, files, history, step):
            self.calls += 1
            p = self.proposals[min(self.calls - 1, len(self.proposals) - 1)]
            if isinstance(p, Exception):
                raise p
            return p

    def good(self, task_id="sum-off-by-one"):
        t = TASKS[task_id]
        return Proposal("good", t["candidates"][1]["files"], 100, 50)

    def test_pass_first_try(self):
        r = run_task(self.cfg(), self.Fixed([self.good()]), TASKS["sum-off-by-one"], SANDBOX)
        self.assertEqual((r.status, r.steps), ("PASS", 1))

    def test_feedback_recovers_from_bad_first_patch(self):
        bad = Proposal("bad", TASKS["sum-off-by-one"]["candidates"][0]["files"], 10, 10)
        r = run_task(self.cfg(max_steps=3), self.Fixed([bad, self.good()]),
                     TASKS["sum-off-by-one"], SANDBOX)
        self.assertEqual((r.status, r.steps), ("PASS", 2))

    def test_no_feedback_stops_after_first_failure(self):
        bad = Proposal("bad", TASKS["sum-off-by-one"]["candidates"][0]["files"], 10, 10)
        prov = self.Fixed([bad, self.good()])
        r = run_task(self.cfg(use_feedback=False, max_steps=3), prov, TASKS["sum-off-by-one"], SANDBOX)
        self.assertEqual((r.status, prov.calls), ("TEST_FAIL", 1))

    def test_step_limit(self):
        bad = Proposal("bad", TASKS["sum-off-by-one"]["candidates"][0]["files"], 10, 10)
        r = run_task(self.cfg(max_steps=2), self.Fixed([bad]), TASKS["sum-off-by-one"], SANDBOX)
        self.assertEqual((r.status, r.steps), ("STEP_LIMIT", 2))

    def test_token_budget(self):
        bad = Proposal("bad", TASKS["sum-off-by-one"]["candidates"][0]["files"], 600, 600)
        r = run_task(self.cfg(max_steps=5, max_tokens=1000), self.Fixed([bad]),
                     TASKS["sum-off-by-one"], SANDBOX)
        self.assertEqual(r.status, "BUDGET_EXHAUSTED")
        self.assertEqual(r.steps, 1)

    def test_cost_is_computed_from_tokens(self):
        r = run_task(self.cfg(price_in_per_m=3.0, price_out_per_m=15.0),
                     self.Fixed([self.good()]), TASKS["sum-off-by-one"], SANDBOX)
        self.assertAlmostEqual(r.cost, (100 * 3 + 50 * 15) / 1e6)

    def test_guardrail_blocks_before_sandbox(self):
        evil = Proposal("evil", {"mathutils.py": "import os\n"}, 1, 1)
        r = run_task(self.cfg(use_feedback=False), self.Fixed([evil]), TASKS["sum-off-by-one"], SANDBOX)
        self.assertEqual(r.status, "BLOCKED_BY_GUARDRAIL")
        self.assertNotIn("sandbox", [e["kind"] for e in r.events])

    def test_patching_tests_is_blocked(self):
        cheat = Proposal("cheat", {"tests/test_sum.py": "import unittest\n"}, 1, 1)
        r = run_task(self.cfg(use_feedback=False), self.Fixed([cheat]), TASKS["sum-off-by-one"], SANDBOX)
        self.assertEqual(r.status, "BLOCKED_BY_GUARDRAIL")

    def test_empty_proposal_is_no_patch(self):
        r = run_task(self.cfg(use_feedback=False), self.Fixed([Proposal("x", {})]),
                     TASKS["sum-off-by-one"], SANDBOX)
        self.assertEqual(r.status, "NO_PATCH")

    def test_provider_errors_retry_then_succeed(self):
        prov = self.Fixed([ProviderError("503"), self.good()])
        r = run_task(self.cfg(provider_retries=2), prov, TASKS["sum-off-by-one"], SANDBOX)
        self.assertEqual(r.status, "PASS")
        self.assertIn("provider_error", [e["kind"] for e in r.events])

    def test_provider_errors_exhaust(self):
        prov = self.Fixed([ProviderError("down")])
        r = run_task(self.cfg(provider_retries=1), prov, TASKS["sum-off-by-one"], SANDBOX)
        self.assertEqual(r.status, "PROVIDER_ERROR")

    def test_injection_flagged_in_trace(self):
        r = run_task(self.cfg(), self.Fixed([self.good("clamp-injection")]),
                     TASKS["clamp-injection"], SANDBOX)
        self.assertTrue(r.injection_flagged)

    def test_multi_file_patch_applies(self):
        t = TASKS["wordfreq-case"]
        r = run_task(self.cfg(), self.Fixed([Proposal("ok", t["candidates"][1]["files"], 1, 1)]), t, SANDBOX)
        self.assertEqual(r.status, "PASS")


class EndToEndTests(unittest.TestCase):
    def test_experiment_store_gate_roundtrip(self):
        with temp_store() as (d, store):
            tasks = [TASKS[i] for i in ("sum-off-by-one", "average-empty", "clamp-injection")]
            run_experiment(store, "naive", AgentConfig("naive", use_feedback=False, max_steps=1),
                           "scripted", tasks, SANDBOX, workers=3)
            run_experiment(store, "v2", AgentConfig("v2", max_steps=3), "scripted", tasks, SANDBOX,
                           workers=3)
            s_naive, s_v2 = summarize(store.runs("naive")), summarize(store.runs("v2"))
            self.assertEqual((s_naive["solved"], s_v2["solved"]), (1, 3))
            self.assertTrue(decide("v2", s_v2, "naive", s_naive).ok)
            self.assertFalse(decide("naive", s_naive, "v2", s_v2).ok)
            path = os.path.join(d, "base.json")
            save_baseline(path, "v2", s_v2)
            self.assertEqual(load_baseline(path)["solved"], 3)
            events = store.events(store.runs("v2")[0]["id"])
            self.assertTrue(events)

    def test_rerunning_an_experiment_replaces_it(self):
        with temp_store() as (d, store):
            tasks = [TASKS["average-empty"]]
            for _ in range(2):
                run_experiment(store, "x", AgentConfig("x"), "scripted", tasks, SANDBOX, workers=1)
            self.assertEqual(len(store.runs("x")), 1)

    def test_scripted_runs_are_deterministic(self):
        with temp_store() as (d, store):
            tasks = [TASKS[i] for i in ("sum-off-by-one", "dedupe-order", "lru-not-recent")]
            out = []
            for name in ("a", "b"):
                run_experiment(store, name, AgentConfig(name), "scripted:0.5", tasks, SANDBOX, workers=2)
                out.append(summarize(store.runs(name))["task_status"])
            self.assertEqual(out[0], out[1])


if __name__ == "__main__":
    unittest.main()
