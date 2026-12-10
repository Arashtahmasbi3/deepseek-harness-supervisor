"""Phase 2 rebuild/migration tests."""
from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from supervisor import rebuild  # noqa: E402
from supervisor.history import History  # noqa: E402


def _zstd(home: Path, session: str, total: int) -> None:
    d = home / "sessions" / "--workspace--" / session
    d.mkdir(parents=True)
    raw = d / "session.jsonl"
    raw.write_text(
        json.dumps({"type": "session", "sessionId": session}) + "\n"
        + json.dumps({
            "type": "assistant/message", "seq": 1,
            "data": {"turn": 1, "step": 1, "usage": {
                "inputTokens": total, "outputTokens": 0,
                "cacheReadTokens": 0, "cacheWriteTokens": 0, "totalTokens": total,
            }},
        }) + "\n",
        encoding="utf-8",
    )
    subprocess.run(
        ["node", str(ROOT / "tests" / "fixture_zstd.js"), str(raw), str(d / "session.v4.jsonl.zstd")],
        check=True, capture_output=True, text=True,
    )


def _project(base: Path, name: str, home: Path, session: str, old_total: int) -> None:
    p = base / "projects" / name
    (p / "state").mkdir(parents=True)
    (p / "workspace").mkdir()
    (p / "config.json").write_text(json.dumps({
        "goal_file": "goal.md", "plan_file": "plan.json",
        "workspace": "workspace", "state_dir": "state",
        "executor": {"mode": "dsh", "dsh_home": str(home)},
        "judge": {"enabled": True, "model": "qwen3:4b"},
        "git": {"enabled": False},
    }), encoding="utf-8")
    (p / "goal.md").write_text("# goal\n", encoding="utf-8")
    (p / "plan.json").write_text(json.dumps({"steps": []}), encoding="utf-8")
    (p / "state" / "state.json").write_text(json.dumps({
        "phase": "running", "current": "s1", "dsh_session": session,
        "updated_at": "2026-12-09T01:00:00+03:30",
        "steps": {"s1": {"status": "passed"}},
        "stats": {
            "executor_calls": 1, "judge_calls": 0, "blocked_events": 0,
            "input_tokens": old_total, "output_tokens": 0, "cache_tokens": 0,
            "total_tokens": old_total,
        },
    }), encoding="utf-8")


def _old_db(path: Path) -> None:
    con = sqlite3.connect(str(path))
    con.executescript(
        """
        CREATE TABLE samples (
            ts REAL PRIMARY KEY, ollama_up INTEGER NOT NULL, model_count INTEGER NOT NULL,
            ollama_cpu REAL NOT NULL, ollama_eval INTEGER NOT NULL, ds_out INTEGER NOT NULL,
            system_cpu REAL NOT NULL, system_ram REAL NOT NULL, system_gpu REAL NOT NULL,
            vram REAL NOT NULL
        );
        """
    )
    con.execute(
        "INSERT INTO samples VALUES (?,?,?,?,?,?,?,?,?,?)",
        (time.time() - 60, 1, 2, 1.0, 10, 99999, 1.0, 2.0, 3.0, 4.0),
    )
    con.commit()
    con.close()


class TestHistoryMigration(unittest.TestCase):
    def test_old_schema_is_backed_up_and_legacy_values_are_flagged(self):
        tmp = Path(tempfile.mkdtemp(prefix="migrate-"))
        db = tmp / "telemetry.sqlite"
        _old_db(db)
        h = History(db)
        try:
            self.assertTrue(h.migration_backup and Path(h.migration_backup).is_file())
            self.assertEqual(h.get_meta("schema_version"), "3")
            self.assertEqual(h.count(), 1)
            series = h.series(7 * 86400)
            self.assertEqual(series["ds_out"][0], None)
            self.assertIn(series["ds_out_quality"][0], {"legacy-unverified"})
        finally:
            h.close()
        # raw history is preserved in the legacy table
        con = sqlite3.connect(str(db))
        tables = {row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertTrue(any(name.startswith("samples_legacy_") for name in tables))
        con.close()

    def test_unknown_tokens_are_null_not_zero(self):
        tmp = Path(tempfile.mkdtemp(prefix="unknown-"))
        h = History(tmp / "telemetry.sqlite")
        try:
            h.record({
                "ts": time.time(),
                "ollama": {"up": True, "model_count": 1, "cpu_pct": 0.0, "tokens": {}},
                "deepseek": {"tokens": None, "tokens_known": False},
                "system": {"cpu_pct": 0, "ram_pct": 0, "gpu_pct": 0, "vram_used_mb": 0},
            })
            self.assertIsNone(h.series(7 * 86400)["ds_out"][0])
        finally:
            h.close()


class TestRebuild(unittest.TestCase):
    def test_rebuild_uses_session_and_keeps_old_stats(self):
        tmp = Path(tempfile.mkdtemp(prefix="rebuild-"))
        home = tmp / "dsh-home"
        _zstd(home, "s1", 110)
        _zstd(home, "s2", 220)
        _project(tmp, "p1", home, "s1", 10)
        _project(tmp, "p2", home, "s2", 999)
        _project(tmp, "p3", home, "", 0)
        db = tmp / "telemetry.sqlite"
        old = sqlite3.connect(str(db))
        old.execute("PRAGMA journal_mode=WAL")
        old.close()

        report = rebuild.run(root=tmp, db_path=db, apply=True)
        self.assertEqual(report["summary"]["projects"], 3)
        self.assertEqual(report["summary"]["rebuilt"], 2)
        self.assertTrue(Path(report["md_report"]).is_file())
        self.assertTrue(Path(report["json_report"]).is_file())
        p1 = json.loads((tmp / "projects" / "p1" / "state" / "state.json").read_text(encoding="utf-8"))
        self.assertEqual(p1["stats"]["total_tokens"], 110)
        self.assertEqual(p1["stats"]["stats_legacy_tokens"]["total_tokens"], 10)
        self.assertEqual(p1["stats"]["token_source"], "dsh-session-incremental")
        p3 = json.loads((tmp / "projects" / "p3" / "state" / "state.json").read_text(encoding="utf-8"))
        self.assertEqual(p3["stats"]["token_source"], "unknown")
        self.assertEqual(p3["stats"]["total_tokens"], 0, "unknown must not be replaced with a new zero")

    def test_dry_run_does_not_change_state_stats(self):
        tmp = Path(tempfile.mkdtemp(prefix="rebuild-dry-"))
        home = tmp / "dsh-home"
        _zstd(home, "s1", 110)
        _project(tmp, "p1", home, "s1", 10)
        db = tmp / "telemetry.sqlite"
        old = sqlite3.connect(str(db))
        old.close()
        rebuild.run(root=tmp, db_path=db, apply=False)
        p1 = json.loads((tmp / "projects" / "p1" / "state" / "state.json").read_text(encoding="utf-8"))
        self.assertEqual(p1["stats"]["total_tokens"], 10)


if __name__ == "__main__":
    unittest.main(verbosity=2)
