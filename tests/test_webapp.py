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


if __name__ == "__main__":
    unittest.main()
