"""Usage contract tests: incremental vs cumulative, dedupe, partial, sessions."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from supervisor import dsh_usage, executor, usage  # noqa: E402


def _write_zstd(tmp: Path, name: str, lines: list[dict]) -> Path:
    raw = tmp / f"{name}.jsonl"
    out = tmp / f"{name}.jsonl.zstd"
    raw.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in lines) + "\n", encoding="utf-8")
    subprocess.run(
        ["node", str(ROOT / "tests" / "fixture_zstd.js"), str(raw), str(out)],
        check=True,
        capture_output=True,
        text=True,
    )
    return out


def _run_js(path: Path, env=None):
    import os

    run_env = dict(os.environ)
    run_env.update(env or {})
    result = subprocess.run(
        ["node", str(ROOT / "supervisor" / "zstd_usage.js"), str(path)],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=run_env,
    )
    return json.loads(result.stdout)


def _session_line(session="s1"):
    return {"type": "session", "sessionId": session}


def _message(seq, turn, step, input_tokens, output_tokens, cache=0, total=None, mode=None):
    data = {
        "turn": turn,
        "step": step,
        "usage": {
            "inputTokens": input_tokens,
            "outputTokens": output_tokens,
            "cacheReadTokens": cache,
            "cacheWriteTokens": 0,
            "totalTokens": total if total is not None else input_tokens + output_tokens + cache,
        },
    }
    if mode:
        data["usageMode"] = mode
    return {"type": "assistant/message", "seq": seq, "data": data}


class TestUsageMath(unittest.TestCase):
    def test_incremental_events_are_summed_per_unique_step(self):
        events = [
            {"key": "t1:s1", "usage": {"inputTokens": 100, "outputTokens": 10, "totalTokens": 110}},
            {"key": "t1:s2", "usage": {"inputTokens": 50, "outputTokens": 20, "cacheReadTokens": 30, "totalTokens": 100}},
        ]
        result = usage.aggregate_events(events)
        self.assertEqual(result["method"], "incremental")
        self.assertEqual(result["tokens"]["total"], 210)
        self.assertEqual(result["tokens"]["input"], 150)
        self.assertEqual(result["tokens"]["cache_read"], 30)

    def test_cumulative_events_are_not_summed(self):
        events = [
            {"key": "t1:s1", "usage": {"inputTokens": 100, "totalTokens": 110}, "mode": "cumulative"},
            {"key": "t1:s2", "usage": {"inputTokens": 140, "totalTokens": 160}, "mode": "cumulative"},
        ]
        result = usage.aggregate_events(events)
        self.assertEqual(result["method"], "cumulative")
        self.assertEqual(result["tokens"]["total"], 160)

    def test_duplicate_event_key_is_counted_once(self):
        events = [
            {"key": "t1:s1", "usage": {"totalTokens": 100}},
            {"key": "t1:s1", "usage": {"totalTokens": 150}},
        ]
        result = usage.aggregate_events(events)
        self.assertEqual(result["unique"], 1)
        self.assertEqual(result["tokens"]["total"], 150)

    def test_status_lines_are_summed_not_maxed(self):
        raw = "\n".join(
            [
                '{"type":"status","phase":"step_end","turn":1,"step":1,"usage":{"inputTokens":100,"outputTokens":10,"cacheReadTokens":0,"totalTokens":110}}',
                '{"type":"status","phase":"step_end","turn":1,"step":2,"usage":{"inputTokens":50,"outputTokens":20,"cacheReadTokens":30,"totalTokens":100}}',
            ]
        )
        result = executor.extract_usage(raw)
        self.assertEqual(result["total"], 210)
        self.assertEqual(result["method"], "incremental")
        self.assertEqual(result["unique_events"], 2)


class TestZstdUsage(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="usage-js-"))

    def test_incremental_two_message_fixture(self):
        path = _write_zstd(
            self.tmp,
            "incremental",
            [
                _session_line(),
                _message(1, 1, 1, 100, 10),
                _message(2, 1, 2, 50, 20, cache=30),
            ],
        )
        out = _run_js(path)
        self.assertTrue(out["ok"])
        self.assertEqual(out["usage"]["method"], "incremental")
        self.assertEqual(out["tokens"]["total"], 210)
        self.assertEqual(out["usage"]["unique"], 2)
        self.assertFalse(out["usage"]["partial"])

    def test_cumulative_two_message_fixture(self):
        path = _write_zstd(
            self.tmp,
            "cumulative",
            [
                _session_line(),
                _message(1, 1, 1, 100, 10, total=110, mode="cumulative"),
                _message(2, 1, 2, 140, 20, total=160, mode="cumulative"),
            ],
        )
        out = _run_js(path)
        self.assertEqual(out["usage"]["method"], "cumulative")
        self.assertEqual(out["tokens"]["total"], 160, "cumulative values must not be summed again")

    def test_duplicate_step_is_not_double_counted(self):
        path = _write_zstd(
            self.tmp,
            "duplicate",
            [
                _session_line(),
                _message(1, 1, 1, 100, 0),
                _message(2, 1, 1, 150, 0),
            ],
        )
        out = _run_js(path)
        self.assertEqual(out["usage"]["unique"], 1)
        self.assertEqual(out["tokens"]["total"], 150)

    def test_partial_final_frame_is_uncertain_not_zero(self):
        first = _write_zstd(self.tmp, "p1", [_session_line(), _message(1, 1, 1, 100, 0)])
        second = _write_zstd(self.tmp, "p2", [_message(2, 1, 2, 50, 0)])
        second_bytes = second.read_bytes()
        combined = first.read_bytes() + second_bytes
        partial = self.tmp / "partial.zstd"
        partial.write_bytes(
            combined[: len(combined) - max(8, len(second_bytes) // 2)]
        )
        out = _run_js(partial)
        self.assertTrue(out["usage"]["partial"])
        self.assertTrue(out["usage"]["uncertain"])
        self.assertEqual(out["tokens"]["total"], 100)

    def test_multiple_sessions_are_aggregated_separately(self):
        p1 = _write_zstd(self.tmp, "s1", [_session_line("s1"), _message(1, 1, 1, 10, 1)])
        p2 = _write_zstd(self.tmp, "s2", [_session_line("s2"), _message(1, 1, 1, 20, 2)])
        result = dsh_usage.aggregate_sessions([p1, p2])
        self.assertEqual(result["session_count"], 2)
        self.assertEqual(result["tokens"]["total"], 33)
        self.assertEqual({s["session"] for s in result["sessions"]}, {"s1", "s2"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
