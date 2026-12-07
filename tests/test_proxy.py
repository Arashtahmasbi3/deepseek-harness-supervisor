"""Tests for the optional token proxy parsers and log."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from supervisor import proxy


class TestProxyParsing(unittest.TestCase):
    def test_ollama_usage(self):
        prompt, evaluation, model = proxy.ollama_usage(
            {"model": "qwen3:4b", "prompt_eval_count": 17, "eval_count": 16}
        )
        self.assertEqual((prompt, evaluation, model), (17, 16, "qwen3:4b"))

    def test_openai_usage(self):
        prompt, evaluation, model = proxy.openai_usage(
            {"model": "gpt-x", "usage": {"prompt_tokens": 5, "completion_tokens": 7}}
        )
        self.assertEqual((prompt, evaluation, model), (5, 7, "gpt-x"))

    def test_ollama_ndjson_final_counts(self):
        body = (
            '{"model":"qwen3:4b","message":{"content":"a"},"done":false}\n'
            '{"model":"qwen3:4b","message":{"content":""},"done":true,'
            '"prompt_eval_count":16,"eval_count":8}\n'
        ).encode("utf-8")
        prompt, evaluation, model = proxy._parse_usage("/api/chat", "application/x-ndjson", body)
        self.assertEqual((prompt, evaluation, model), (16, 8, "qwen3:4b"))

    def test_openai_sse_usage(self):
        body = (
            'data: {"model":"gpt-x","choices":[{"delta":{"content":"a"}}]}\n\n'
            'data: {"model":"gpt-x","usage":{"prompt_tokens":5,"completion_tokens":7}}\n\n'
            "data: [DONE]\n\n"
        ).encode("utf-8")
        prompt, evaluation, model = proxy._parse_usage(
            "/v1/chat/completions", "text/event-stream", body
        )
        self.assertEqual((prompt, evaluation, model), (5, 7, "gpt-x"))


class TestProxyLog(unittest.TestCase):
    def test_record_and_recent(self):
        tmp = Path(tempfile.mkdtemp(prefix="dsh-proxy-test-"))
        with patch.object(proxy, "LOGS", tmp), patch.object(proxy, "PROXY_LOG", tmp / "proxy.jsonl"):
            proxy.record("/api/chat", 200, 1.2, 10, 20, "qwen3:4b", False)
            proxy.record("/api/tags", 200, 0.1, 0, 0, "", False)  # ignored
            events = proxy.recent(10)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["prompt_eval_count"], 10)
        self.assertEqual(events[0]["eval_count"], 20)
        self.assertEqual(events[0]["model"], "qwen3:4b")


if __name__ == "__main__":
    unittest.main(verbosity=2)
