"""Tests for persistent history and cost estimation."""

import tempfile
import time
import unittest
from pathlib import Path

from supervisor import history, telemetry


def sample(ts, eval_tokens=0, out_tokens=0):
    return {
        "ts": ts,
        "ollama": {"up": True, "model_count": 1, "cpu_pct": 2.0, "tokens": {"eval": eval_tokens}},
        "deepseek": {"tokens": {"output": out_tokens}},
        "system": {"cpu_pct": 10.0, "ram_pct": 40.0, "gpu_pct": 5.0, "vram_used_mb": 512.0},
    }


class TestHistory(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="dsh-history-test-"))
        self.db = history.History(self.tmp / "telemetry.sqlite", retention_days=7)
        self.addCleanup(self.db.close)

    def test_record_and_series(self):
        now = time.time()
        self.assertTrue(self.db.record(sample(now - 2, 10, 100)))
        self.assertTrue(self.db.record(sample(now - 1, 20, 200)))
        self.assertTrue(self.db.record(sample(now, 30, 300)))
        self.assertEqual(self.db.count(), 3)
        series = self.db.series(60)
        self.assertEqual(len(series["t"]), 3)
        self.assertEqual(series["ollama_eval"][-1], 30)
        self.assertEqual(series["ds_out"][-1], 300)

    def test_subsecond_duplicate_is_ignored(self):
        now = time.time()
        self.assertTrue(self.db.record(sample(now, 1, 1)))
        self.assertFalse(self.db.record(sample(now + 0.1, 2, 2)))
        self.assertEqual(self.db.count(), 1)

    def test_prune_removes_old_rows(self):
        now = time.time()
        self.db.record(sample(now - 8 * 86400, 2, 2))
        self.db.record(sample(now, 1, 1))
        self.assertEqual(self.db.count(), 2)
        self.db.prune(7)
        self.assertEqual(self.db.count(), 1)
        self.assertEqual(self.db.series(7 * 86400)["ollama_eval"][-1], 1)


class TestCost(unittest.TestCase):
    def test_estimate_cost(self):
        prices = {"input": 0.27, "cache": 0.07, "output": 1.10}
        tokens = {"input": 1_000_000, "cache_read": 1_000_000, "output": 1_000_000}
        self.assertAlmostEqual(telemetry.estimate_cost(tokens, prices), 1.44, places=4)

    def test_empty_is_zero(self):
        self.assertEqual(telemetry.estimate_cost({}, {"input": 1, "cache": 1, "output": 1}), 0.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
