"""Tests for Phase 2 telemetry: activity extras, server-log parser, snapshot."""

import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import supervisor.activity as activity
from supervisor import metrics, serverlog, telemetry


class TestActivityMetrics(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="dsh-activity-test-"))
        self.old = (activity.LOGS, activity.ACTIVITY, activity.STATUS)
        activity.LOGS = self.tmp / "logs"
        activity.ACTIVITY = activity.LOGS / "ollama-activity.jsonl"
        activity.STATUS = activity.LOGS / "ollama-status.json"
        self.addCleanup(self._restore)

    def _restore(self):
        activity.LOGS, activity.ACTIVITY, activity.STATUS = self.old

    def test_end_records_token_metrics(self):
        activity.end(
            "verdict", "qwen3:4b", True, "pass", 0.9, 1.2, "ok",
            prompt_eval_count=247, eval_count=47, eval_duration_s=0.9,
        )
        event = json.loads(activity.ACTIVITY.read_text(encoding="utf-8").strip())
        self.assertEqual(event["prompt_eval_count"], 247)
        self.assertEqual(event["eval_count"], 47)
        self.assertEqual(event["eval_duration_s"], 0.9)
        self.assertEqual(event["verdict"], "pass")

    def test_note_is_an_info_event(self):
        activity.note("tick_start", "s1 attempt 1")
        event = json.loads(activity.ACTIVITY.read_text(encoding="utf-8").strip())
        self.assertEqual(event["kind"], "tick_start")
        self.assertEqual(event["verdict"], "info")
        self.assertTrue(event["ok"])


class TestServerLog(unittest.TestCase):
    def test_parses_requests_models_and_cloud_errors(self):
        tmp = Path(tempfile.mkdtemp(prefix="dsh-serverlog-test-"))
        path = tmp / "server.log"
        path.write_text(
            "\n".join(
                [
                    'time=2026-12-07T23:16:31 level=WARN source=manifest.go:1753 msg="bad manifest" name=qwen3:8b',
                    '[GIN] 2026/12/07 - 23:16:08 | 200 |    3.79s | 127.0.0.1 | POST     "/api/chat"',
                    '[GIN] 2026/12/07 - 23:16:27 | 404 |   15.17ms | 127.0.0.1 | POST     "/api/show"',
                    '[GIN] 2026/12/07 - 23:16:30 | 503 |   246.7ms | 127.0.0.1 | POST     "/api/me"',
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        log = serverlog.ServerLog(path)
        log.poll()
        snap = log.snapshot()
        self.assertEqual(snap["total"], 3)
        self.assertEqual(snap["chat_count"], 1)
        self.assertEqual(snap["model_errors"], 1)
        self.assertEqual(snap["cloud_errors"], 1)
        self.assertEqual(snap["bad_manifest"], 1)
        self.assertEqual(snap["chat_latencies"], [3.79])
        self.assertIn("/api/show", snap["last_model_error"])
        self.assertIn("/api/me", snap["last_error"])
        chats = [r for r in snap["recent_requests"] if r["path"] == "/api/chat"]
        self.assertEqual(len(chats), 1)
        self.assertEqual(chats[0]["ts"], "2026-12-07 23:16:08")

        with path.open("a", encoding="utf-8") as handle:
            handle.write(
                '[GIN] 2026/12/07 - 23:16:40 | 200 |    0s | 127.0.0.1 | GET      "/api/tags"\n'
            )
        log.poll()
        self.assertEqual(log.snapshot()["total"], 4)

    def test_tags_health_error_is_not_a_model_error(self):
        tmp = Path(tempfile.mkdtemp(prefix="dsh-serverlog-tags-"))
        path = tmp / "server.log"
        path.write_text(
            '[GIN] 2026/12/08 - 07:00:00 | 500 |   9.85ms | 127.0.0.1 | GET      "/api/tags"\n'
            '[GIN] 2026/12/08 - 07:00:01 | 200 |    1.00s | 127.0.0.1 | POST     "/api/chat"\n',
            encoding="utf-8",
        )
        log = serverlog.ServerLog(path)
        log.poll()
        snap = log.snapshot()
        self.assertEqual(snap["model_errors"], 0)
        self.assertEqual(snap["errors"], 1)
        self.assertEqual(snap["chat_count"], 1)


class TestOllamaProbeAndErrorRate(unittest.TestCase):
    class FakeProbe:
        def __init__(self, data):
            self.data = data
            self.at = time.time()

        def get(self):
            return self.data, self.at

        def start(self):
            return None

    def test_no_chat_means_error_rate_is_none(self):
        client = telemetry.Telemetry()
        client._probe_started = True
        client.probe = self.FakeProbe({"tags": {"models": [{"name": "qwen3:4b"}]}, "ps": None, "version": {"version": "0.40.19"}})
        with patch.object(client.log, "snapshot", return_value={
            "total": 1, "chat_count": 0, "model_errors": 1, "errors": 1,
            "cloud_errors": 0, "bad_manifest": 0, "corrupt": 0,
            "last_error": "", "last_model_error": "", "last_ts": "",
            "requests": {}, "errors_by_path": {"/api/tags": 1}, "chat_latencies": [],
        }):
            snap = client._ollama({"gpu_pct": 0.0, "vram_used_mb": 0.0, "vram_total_mb": 0.0}, {"cpu_pct": 0.0, "rss_mb": 0.0})
        self.assertIsNone(snap["requests"]["error_pct"])
        self.assertIn("هیچ درخواست chat", snap["requests"]["error_label"])
        self.assertTrue(snap["up"])

    def test_error_rate_uses_chat_denominator(self):
        client = telemetry.Telemetry()
        client._probe_started = True
        client.probe = self.FakeProbe({"tags": {"models": []}, "ps": None, "version": None})
        with patch.object(client.log, "snapshot", return_value={
            "total": 4, "chat_count": 4, "model_errors": 1, "errors": 1,
            "cloud_errors": 0, "bad_manifest": 0, "corrupt": 0,
            "last_error": "", "last_model_error": "", "last_ts": "",
            "requests": {}, "errors_by_path": {"/api/chat": 1}, "chat_latencies": [],
        }):
            snap = client._ollama({"gpu_pct": 0.0, "vram_used_mb": 0.0, "vram_total_mb": 0.0}, {"cpu_pct": 0.0, "rss_mb": 0.0})
        self.assertEqual(snap["requests"]["error_pct"], 25.0)
        self.assertEqual(snap["requests"]["error_label"], "1 خطا از 4 chat")

    def test_probe_get_is_nonblocking_without_data(self):
        probe = telemetry.OllamaProbe(timeout=5)
        started = time.monotonic()
        data, at = probe.get()
        self.assertIsNone(data)
        self.assertEqual(at, 0.0)
        self.assertLess(time.monotonic() - started, 0.1)


class TestTelemetrySnapshot(unittest.TestCase):
    def test_snapshot_shape_and_token_sum(self):
        client = telemetry.Telemetry()
        client._ensure_ds_worker = lambda: None
        client.history_db = None
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        events = [
            {
                "ts": now, "kind": "verdict", "model": "qwen3:4b", "ok": True,
                "verdict": "pass", "confidence": 0.9, "latency_s": 2.0,
                "prompt_eval_count": 10, "eval_count": 5, "detail": "ok",
            }
        ]
        with patch.object(client, "_ollama", return_value={
            "up": True, "version": "0.40.19", "models": [], "model_count": 0,
            "loaded": [], "cpu_pct": 1.0, "rss_mb": 100.0, "gpu_pct": 0.0,
            "vram_used_mb": 0.0, "vram_total_mb": 6144.0,
            "requests": {"total": 1, "chat": 1, "errors": 0},
            "recent_requests": [{"ts": now, "path": "/api/chat", "status": 200, "duration_s": 1.0, "ok": True}],
            "last_error": "", "chat_latencies": [], "last_request_ts": "",
        }), patch.object(client, "_deepseek", return_value={
            "available": True, "session": "s", "model": "deepseek-flash",
            "provider": "deepseek-official", "steps": 3, "tool_calls": 2,
            "tokens": {"input": 100, "output": 50, "cache_read": 0,
                       "cache_write": 0, "total": 150},
            "last_time": 0, "cpu_pct": 0.0, "rss_mb": 0.0,
        }), patch("supervisor.telemetry.metrics.system", return_value={
            "cpu_pct": 10.0, "ram_used_gb": 8.0, "ram_total_gb": 32.0,
            "ram_pct": 25.0, "gpu_pct": 5.0, "vram_used_mb": 512.0,
            "vram_total_mb": 6144.0, "gpu_available": True,
        }), patch("supervisor.telemetry.metrics.process_usage_many", return_value={
            "ollama": {"cpu_pct": 1.0, "rss_mb": 100.0},
            "deepseek": {"cpu_pct": 0.0, "rss_mb": 0.0},
        }), patch("supervisor.telemetry.activity.recent", return_value=events), \
             patch("supervisor.telemetry.proxy.recent", return_value=[]), \
             patch.object(client.log, "poll"), patch.object(client.log, "snapshot", return_value={
                 "total": 1, "chat_count": 1, "errors": 0, "model_errors": 0,
                 "cloud_errors": 0, "bad_manifest": 0, "corrupt": 0,
                 "last_error": "", "last_model_error": "", "last_ts": "",
                 "requests": {"/api/chat": 1}, "errors_by_path": {},
                 "chat_latencies": [],
             }):
            snap = client.snapshot(force=True)
        self.assertEqual(snap["ollama"]["tokens"]["prompt"], 10)
        self.assertEqual(snap["ollama"]["tokens"]["eval"], 5)
        self.assertEqual(snap["deepseek"]["tokens"]["total"], 150)
        self.assertEqual(snap["rates"]["events_per_min"], 1)
        self.assertEqual(snap["rates"]["bpm"], 1)
        self.assertEqual(len(snap["server_requests"]), 1)
        self.assertEqual(len(snap["series"]["t"]), 1)
        self.assertEqual(snap["system"]["gpu_pct"], 5.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
