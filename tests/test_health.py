"""Tests for the end-to-end health check (network-free via mocks)."""

import json
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

from supervisor import executor, health


class TestReport(unittest.TestCase):
    def test_ok_ignores_skipped_but_not_failed(self):
        report = health.Report()
        report.add("a", True, "ok")
        report.add("b", False, "down", skipped=True)
        self.assertTrue(report.ok)
        report.add("c", False, "real failure")
        self.assertFalse(report.ok)
        self.assertEqual([c.name for c in report.failed], ["c"])


class TestPanelCheck(unittest.TestCase):
    def test_reads_fresh_event_from_panel(self):
        now = time.time()

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                body = json.dumps({
                    "ollama": {"up": True},
                    "events": [{"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "kind": "verdict", "verdict": "pass"}],
                }).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            check = health._panel_check(f"http://127.0.0.1:{server.server_address[1]}", now - 2)
        finally:
            server.shutdown()
            server.server_close()
        self.assertTrue(check.ok, check.detail)

    def test_unreachable_panel_is_skipped(self):
        check = health._panel_check("http://127.0.0.1:9", time.time())
        self.assertTrue(check.skipped)
        self.assertTrue(check.ok)


class TestHealthRun(unittest.TestCase):
    def test_full_chain_with_mocks(self):
        def fake_ping(self):
            if self.base_url.endswith(":9"):
                return False, "dead"
            return True, f"{self.model} ready"

        def fake_exec(project, prompt, timeout=0.0):
            (project.workspace / "health.txt").write_text("CONNECTION-OK", encoding="utf-8")
            return executor.ExecResult(True, 0, output="done", mode="dsh")

        def fake_recent(limit=120):
            return [{
                "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
                "kind": "verdict", "model": "qwen3:4b", "ok": True,
                "verdict": "pass", "confidence": 0.99, "detail": "ok",
            }]

        with patch.object(health.guard, "ensure", return_value=True), \
             patch.object(health.Judge, "ping", fake_ping), \
             patch.object(health.preflight, "check", return_value=(True, "ready")), \
             patch.object(health.executor, "exec_dsh", side_effect=fake_exec), \
             patch.object(health.Judge, "verdict", return_value={
                 "verdict": "pass", "confidence": 0.99, "reason": "ok", "gaps": [],
             }), \
             patch.object(health.activity, "recent", side_effect=fake_recent), \
             patch.object(health, "_panel_check", return_value=health.Check("panel_live", True, "ok")):
            report = health.run(use_dsh=True, ensure=True)

        self.assertTrue(report.ok, report.public())
        names = [c.name for c in report.checks]
        for expected in ("ollama_ready", "judge_model", "preflight_gate", "dead_judge_rejected",
                         "dsh_executor", "machine_checks", "ollama_verdict", "activity_ledger", "panel_live"):
            self.assertIn(expected, names)
        self.assertIn("سالم", health.render(report))


if __name__ == "__main__":
    unittest.main(verbosity=2)
