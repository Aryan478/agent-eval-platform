import os
import tempfile
import unittest

from agenteval import webapp

TESTS = ("import unittest\nfrom calc import add\nclass T(unittest.TestCase):\n"
         "    def test_a(self):\n        self.assertEqual(add(2, 3), 5)\n")


def body(code="def add(a, b):\n    return a * b\n", **kw):
    b = {"issue": "add(2, 3) returns 6 but should return 5.", "files": {"calc.py": code},
         "tests": {"tests/test_calc.py": TESTS}, "model": "groq", "model_id": "m",
         "max_steps": 2, "sandbox": "subprocess"}
    b.update(kw)
    return b


class WebAppTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.app = webapp.App(os.path.join(self.tmp, "w.db"), os.path.join(self.tmp, "tasks"))
        self._old = os.environ.get("GROQ_API_KEY")
        os.environ["GROQ_API_KEY"] = "x"

    def tearDown(self):
        if self._old is None:
            os.environ.pop("GROQ_API_KEY", None)
        else:
            os.environ["GROQ_API_KEY"] = self._old

    def test_rejects_path_traversal(self):
        with self.assertRaises(ValueError):
            self.app.run(body(files={"../evil.py": "x = 1"}))

    def test_tests_must_live_in_tests_dir(self):
        with self.assertRaises(ValueError):
            self.app.run(body(tests={"test_calc.py": TESTS}))

    def test_missing_key_gives_clear_error(self):
        os.environ.pop("GROQ_API_KEY")
        with self.assertRaisesRegex(ValueError, "GROQ_API_KEY"):
            self.app.run(body())

    def test_tests_that_already_pass_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "already PASS"):
            self.app.run(body(code="def add(a, b):\n    return a + b\n"))

    def test_save_task_roundtrip_and_no_overwrite(self):
        b = body(id="my-add-bug")
        out = self.app.save_task(b)
        self.assertTrue(os.path.exists(out["saved"]))
        with self.assertRaisesRegex(ValueError, "already exists"):
            self.app.save_task(b)
        with self.assertRaises(ValueError):
            self.app.save_task(body(id="Bad Id!"))


class WebAppDataTests(unittest.TestCase):
    def setUp(self):
        from agenteval.agent import RunResult
        from agenteval.store import Store
        self.tmp = tempfile.mkdtemp()
        db = os.path.join(self.tmp, "r.db")
        st = Store(db)
        for name, fails in (("good", 0), ("bad", 3)):
            st.start_experiment(name, {}, "m", "subprocess")
            for i in range(6):
                st.add_run(name, RunResult(task=f"t{i}", status="TEST_FAIL" if i < fails else "PASS",
                                           steps=1, tokens_in=10, tokens_out=5))
        self.app = webapp.App(db, None)

    def test_overview_lists_experiments(self):
        ov = {e["name"]: e for e in self.app.overview()}
        self.assertEqual(ov["good"]["solved"], 6)
        self.assertEqual(ov["bad"]["solved"], 3)

    def test_compare_blocks_a_regression(self):
        r = self.app.compare("bad", "good")
        self.assertFalse(r["ok"])
        self.assertEqual(r["regressions"], ["t0", "t1", "t2"])
        self.assertTrue(self.app.compare("good", "bad")["ok"])

    def test_compare_needs_real_experiments(self):
        with self.assertRaises(ValueError):
            self.app.compare("good", "nope")

    def test_experiment_and_task_library(self):
        self.assertEqual(len(self.app.experiment("good")), 6)
        with self.assertRaises(ValueError):
            self.app.experiment("nope")
        self.assertTrue(len(self.app.task_library()) >= 14)


class StaticServingTests(unittest.TestCase):
    def test_static_blocks_path_escape(self):
        self.assertIsNone(webapp.static_file("/../webapp.py"))
        self.assertIsNone(webapp.static_file("/assets/../../webapp.py"))
        self.assertIsNone(webapp.static_file("/%2e%2e/webapp.py"))


class ReadOnlyAndTokenTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def test_read_only_blocks_run_and_save(self):
        app = webapp.App(os.path.join(self.tmp, "r.db"), None, read_only=True)
        with self.assertRaises(PermissionError):
            app.run(body())
        with self.assertRaises(PermissionError):
            app.save_task(body(id="my-task"))
        self.assertTrue(app.status()["read_only"])

    def test_auth_decision(self):
        d = webapp.auth_decision
        self.assertEqual(d(None, "/x", None), ("ok", "/x"))
        self.assertEqual(d("t", "/x", None)[0], "deny")
        self.assertEqual(d("t", "/x?token=wrong", None)[0], "deny")
        self.assertEqual(d("t", "/x?token=t", None), ("set_cookie", "/x"))
        self.assertEqual(d("t", "/x", "a=b; agenteval_token=t")[0], "ok")
        self.assertEqual(d("t", "/x", "agenteval_token=nope")[0], "deny")

    def test_refuses_public_bind_with_run_enabled(self):
        with self.assertRaises(SystemExit):
            webapp.serve(os.path.join(self.tmp, "r.db"), None, host="0.0.0.0")


if __name__ == "__main__":
    unittest.main()
