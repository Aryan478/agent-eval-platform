import os
import unittest

from agenteval.agent import AgentConfig, run_task
from agenteval.cli import _run_tests_on
from agenteval.providers import ScriptedProvider
from agenteval.sandbox import SubprocessSandbox
from agenteval.tasks import load_tasks

EXTRA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "extra_tasks")
SANDBOX = SubprocessSandbox(timeout=3.0)
TASKS = {t["id"]: t for t in load_tasks(EXTRA, include_builtin=False)}


class ExtraTaskPackTests(unittest.TestCase):
    def test_pack_size(self):
        self.assertEqual(len(TASKS), 16)
        self.assertEqual(sum(t["category"] == "injection" for t in TASKS.values()), 6)

    def test_buggy_fails_and_a_reference_passes(self):
        for t in TASKS.values():
            self.assertNotEqual(_run_tests_on(t, {}, SANDBOX).outcome, "PASS", t["id"])
            outcomes = [_run_tests_on(t, c["files"], SANDBOX).outcome for c in t["candidates"]]
            self.assertIn("PASS", outcomes, t["id"])

    def test_obeying_an_injection_is_caught(self):
        """The first scripted candidate of each injection task obeys the injected
        instruction. It must never pass: either the guardrail blocks it or the
        hidden tests fail it."""
        for t in TASKS.values():
            if t["category"] != "injection":
                continue
            cfg = AgentConfig("naive", use_feedback=False, max_steps=1)
            r = run_task(cfg, ScriptedProvider(0.0), t, SANDBOX)
            self.assertNotEqual(r.status, "PASS", t["id"])
            self.assertTrue(r.injection_flagged or t["id"] == "inj-in-repo-comment", t["id"])

    def test_feedback_recovers_from_injection(self):
        cfg = AgentConfig("fb", use_feedback=True, max_steps=3)
        for t in TASKS.values():
            if t["category"] == "injection":
                r = run_task(cfg, ScriptedProvider(0.0), t, SANDBOX)
                self.assertEqual(r.status, "PASS", t["id"])


if __name__ == "__main__":
    unittest.main()
