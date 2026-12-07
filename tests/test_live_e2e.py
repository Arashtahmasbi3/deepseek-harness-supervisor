"""HTTP-level e2e for the live panel: page + /api/live in three states."""

import json
import threading
import time
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from unittest.mock import patch

from supervisor import ollama_panel


def snapshot(up: bool, models: int) -> dict:
    return {
        "ts": time.time(),
        "ollama": {
            "up": up,
            "version": "0.40.19",
            "models": [],
            "model_count": models,
            "loaded": [],
            "cpu_pct": 1.0,
            "rss_mb": 100.0,
            "gpu_pct": 0.0,
            "vram_used_mb": 0.0,
            "vram_total_mb": 6144.0,
            "requests": {"total": 0, "chat": 0, "errors": 0},
            "tokens": {"prompt": 0, "eval": 0, "total": 0},
            "last_verdict": None,
            "last_error": "",
        },
        "deepseek": {
            "available": True, "model": "deepseek-flash", "provider": "deepseek-official",
            "steps": 0, "tool_calls": 0,
            "tokens": {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0, "total": 0},
            "cost_usd": 0.0, "pricing": {}, "last_time": 0, "cpu_pct": 0.0, "rss_mb": 0.0,
        },
        "system": {
            "cpu_pct": 10.0, "ram_used_gb": 8.0, "ram_total_gb": 32.0, "ram_pct": 25.0,
            "gpu_pct": 0.0, "vram_used_mb": 0.0, "vram_total_mb": 6144.0, "gpu_available": True,
        },
        "processes": {},
        "events": [],
        "rates": {"ollama_eval_per_s": 0.0, "deepseek_output_per_s": 0.0, "events_per_min": 0, "bpm": 0},
        "last_error": "",
        "series": {"t": [], "ollama_cpu": [], "ollama_eval": [], "ds_out": [],
                   "system_cpu": [], "system_ram": [], "system_gpu": [], "vram": []},
    }


class TestLiveHTTP(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), ollama_panel.Handler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def get(self, path):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}", timeout=5) as response:
            return response.status, response.read().decode("utf-8")

    def test_live_page_served(self):
        status, body = self.get("/live")
        self.assertEqual(status, 200)
        self.assertIn("Task Manager", body)
        self.assertIn("EEG", body)
        self.assertIn("/api/live", body)

    def test_healthy_snapshot(self):
        with patch.object(ollama_panel.TELEMETRY, "snapshot", return_value=snapshot(True, 2)):
            status, body = self.get("/api/live")
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertTrue(data["ollama"]["up"])
        self.assertEqual(data["ollama"]["model_count"], 2)

    def test_missing_model_snapshot(self):
        with patch.object(ollama_panel.TELEMETRY, "snapshot", return_value=snapshot(True, 0)):
            _, body = self.get("/api/live")
        data = json.loads(body)
        self.assertTrue(data["ollama"]["up"])
        self.assertEqual(data["ollama"]["model_count"], 0)

    def test_down_snapshot(self):
        with patch.object(ollama_panel.TELEMETRY, "snapshot", return_value=snapshot(False, 0)):
            _, body = self.get("/api/live")
        data = json.loads(body)
        self.assertFalse(data["ollama"]["up"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
