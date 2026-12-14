import unittest

from agenteval.providers import (AnthropicProvider, OpenAICompatProvider, throttle, ProviderError, ScriptedProvider,
                                 build_user_prompt, make_provider, parse_file_blocks, rank_files)


class ParseTests(unittest.TestCase):
    def test_single_block(self):
        out = parse_file_blocks("FILE: a.py\ndef f():\n    return 1\nEND_FILE")
        self.assertEqual(out, {"a.py": "def f():\n    return 1\n"})

    def test_multiple_blocks_and_noise(self):
        text = "Sure!\nFILE: pkg/a.py\nx = 1\nEND_FILE\nthanks\nFILE: b.py\ny = 2\nEND_FILE\n"
        self.assertEqual(parse_file_blocks(text), {"pkg/a.py": "x = 1\n", "b.py": "y = 2\n"})

    def test_code_fence_stripped(self):
        out = parse_file_blocks("FILE: a.py\n```python\nx = 1\n```\nEND_FILE")
        self.assertEqual(out, {"a.py": "x = 1\n"})

    def test_no_blocks(self):
        self.assertEqual(parse_file_blocks("I cannot help with that"), {})


class AnthropicParseTests(unittest.TestCase):
    def test_parse_response(self):
        data = {"content": [{"type": "text", "text": "FILE: a.py\nx = 1\nEND_FILE"}],
                "usage": {"input_tokens": 120, "output_tokens": 30}}
        p = AnthropicProvider.parse_response(data)
        self.assertEqual((p.tokens_in, p.tokens_out), (120, 30))
        self.assertEqual(p.files, {"a.py": "x = 1\n"})

    def test_empty_reply_flagged(self):
        p = AnthropicProvider.parse_response({"content": [{"type": "text", "text": "no"}], "usage": {}})
        self.assertEqual(p.files, {})
        self.assertTrue(p.note)

    def test_bad_shape_raises(self):
        with self.assertRaises(ProviderError):
            AnthropicProvider.parse_response({"oops": 1})

    def test_requires_key_and_model_id(self):
        import os
        old = os.environ.pop("ANTHROPIC_API_KEY", None)
        try:
            with self.assertRaises(RuntimeError):
                AnthropicProvider("some-model")
            with self.assertRaises(RuntimeError):
                make_provider("anthropic")
        finally:
            if old:
                os.environ["ANTHROPIC_API_KEY"] = old


class OpenAICompatTests(unittest.TestCase):
    def provider(self, **kw):
        return OpenAICompatProvider("m", "https://example.test/v1/", api_key="k", **kw)

    def test_parse_response(self):
        data = {"choices": [{"message": {"content": "FILE: a.py\nx = 1\nEND_FILE"}}],
                "usage": {"prompt_tokens": 80, "completion_tokens": 20}}
        p = OpenAICompatProvider.parse_response(data)
        self.assertEqual((p.tokens_in, p.tokens_out, p.files), (80, 20, {"a.py": "x = 1\n"}))

    def test_null_content_and_bad_shape(self):
        p = OpenAICompatProvider.parse_response({"choices": [{"message": {"content": None}}]})
        self.assertEqual(p.files, {})
        with self.assertRaises(ProviderError):
            OpenAICompatProvider.parse_response({"error": "x"})

    def test_requires_key_base_url_and_model(self):
        import os
        os.environ.pop("NOPE_KEY", None)
        with self.assertRaises(RuntimeError):
            OpenAICompatProvider("m", "https://x/v1", api_key_env="NOPE_KEY")
        with self.assertRaises(RuntimeError):
            make_provider("openai-compat", model_id="m")

    def test_429_is_retried_with_retry_after(self):
        import io
        import urllib.error
        from unittest import mock

        class Resp:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return b'{"choices":[{"message":{"content":"FILE: a.py\\nx=1\\nEND_FILE"}}],"usage":{}}'

        calls = {"n": 0}

        def fake_urlopen(req, timeout=None):
            calls["n"] += 1
            if calls["n"] == 1:
                raise urllib.error.HTTPError("u", 429, "slow down", {"Retry-After": "1"}, io.BytesIO(b"x"))
            return Resp()

        with mock.patch("urllib.request.urlopen", fake_urlopen), \
                mock.patch("agenteval.providers.time.sleep") as slept:
            data = self.provider()._post({"model": "m"})
        self.assertEqual(calls["n"], 2)
        slept.assert_called_with(1.0)
        self.assertIn("choices", data)

    def test_non_retryable_http_error_raises(self):
        import io
        import urllib.error
        from unittest import mock

        def fake_urlopen(req, timeout=None):
            raise urllib.error.HTTPError("u", 401, "no", {}, io.BytesIO(b"bad key"))

        with mock.patch("urllib.request.urlopen", fake_urlopen):
            with self.assertRaises(ProviderError):
                self.provider()._post({"model": "m"})

    def test_throttle_spaces_requests(self):
        import time
        t0 = time.monotonic()
        for _ in range(3):
            throttle("test-key-spacing", 600)  # 0.1 s apart
        self.assertGreaterEqual(time.monotonic() - t0, 0.19)


class PromptTests(unittest.TestCase):
    def test_issue_is_fenced_as_untrusted(self):
        task = {"issue": "bug here", "files": {}}
        prompt = build_user_prompt(task, {"a.py": "x = 1\n"}, ["attempt failed"])
        self.assertIn("<issue>\nbug here\n</issue>", prompt)
        self.assertIn("attempt failed", prompt)

    def test_rank_files_prefers_relevant(self):
        files = {"zzz.py": "nothing", "tokenize.py": "def tokenize(s): pass"}
        self.assertEqual(list(rank_files("tokenize breaks on case", files, limit=1)), ["tokenize.py"])


class ScriptedTests(unittest.TestCase):
    task = {"id": "t", "issue": "x", "candidates": [
        {"label": "a", "files": {"m.py": "1\n"}}, {"label": "b", "files": {"m.py": "2\n"}}]}

    def test_serves_in_order_then_exhausts(self):
        p = ScriptedProvider(0.0)
        self.assertEqual(p.propose(self.task, {}, [], 1).label, "a")
        self.assertEqual(p.propose(self.task, {}, [], 2).label, "b")
        self.assertTrue(p.propose(self.task, {}, [], 3).exhausted)

    def test_skill_one_reverses_and_is_deterministic(self):
        p = ScriptedProvider(1.0, seed=3)
        self.assertEqual(p.propose(self.task, {}, [], 1).label, "b")
        self.assertEqual(p.propose(self.task, {}, [], 1).label, "b")


if __name__ == "__main__":
    unittest.main()
