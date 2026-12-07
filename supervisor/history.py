"""Persistent telemetry history with a 7-day retention window.

The in-memory series is enough for a 1–15 minute view, but not for "what
happened an hour ago". One row per second is ~0.6M rows/week and is cheap in
SQLite; the table stores only scalars, never prompts or secrets.
"""

from __future__ import annotations

import math
import sqlite3
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / "logs" / "telemetry.sqlite"

SCHEMA = """
CREATE TABLE IF NOT EXISTS samples (
    ts REAL PRIMARY KEY,
    ollama_up INTEGER NOT NULL,
    model_count INTEGER NOT NULL,
    ollama_cpu REAL NOT NULL,
    ollama_eval INTEGER NOT NULL,
    ds_out INTEGER NOT NULL,
    system_cpu REAL NOT NULL,
    system_ram REAL NOT NULL,
    system_gpu REAL NOT NULL,
    vram REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_samples_ts ON samples(ts);
"""


def _num(value, default=0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


class History:
    def __init__(self, path: Path | None = None, retention_days: int = 7):
        self.path = Path(path) if path else DEFAULT_DB
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.retention_days = max(1, int(retention_days))
        self.lock = threading.RLock()
        self.conn = sqlite3.connect(str(self.path), check_same_thread=False, timeout=10)
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        self.conn.executescript(SCHEMA)
        self.conn.commit()
        self._last_ts = 0.0
        self._records = 0
        self.prune()

    def record(self, snapshot: dict) -> bool:
        """Insert one scalar sample; dedupe sub-second calls."""
        try:
            ts = _num(snapshot.get("ts"), time.time())
            if ts <= 0 or ts - self._last_ts < 0.4:
                return False
            ollama = snapshot.get("ollama") or {}
            deepseek = snapshot.get("deepseek") or {}
            system = snapshot.get("system") or {}
            tokens = ollama.get("tokens") or {}
            ds_tokens = deepseek.get("tokens") or {}
            row = (
                ts,
                1 if ollama.get("up") else 0,
                _int(ollama.get("model_count")),
                _num(ollama.get("cpu_pct")),
                _int(tokens.get("eval")),
                _int(ds_tokens.get("output")),
                _num(system.get("cpu_pct")),
                _num(system.get("ram_pct")),
                _num(system.get("gpu_pct")),
                _num(system.get("vram_used_mb")),
            )
            with self.lock:
                self.conn.execute(
                    """
                    INSERT OR REPLACE INTO samples
                    (ts, ollama_up, model_count, ollama_cpu, ollama_eval, ds_out,
                     system_cpu, system_ram, system_gpu, vram)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    row,
                )
                self.conn.commit()
                self._last_ts = ts
                self._records += 1
                if self._records % 500 == 0:
                    self._prune_locked()
            return True
        except Exception:  # noqa: BLE001 - history must never break the panel
            return False

    def _prune_locked(self, days: int | None = None) -> int:
        cutoff = time.time() - max(1, int(days or self.retention_days)) * 86400
        cur = self.conn.execute("DELETE FROM samples WHERE ts < ?", (cutoff,))
        self.conn.commit()
        return cur.rowcount

    def prune(self, days: int | None = None) -> int:
        with self.lock:
            return self._prune_locked(days)

    def series(self, seconds: int = 3600, max_points: int = 1200) -> dict:
        seconds = max(60, min(7 * 86400, int(seconds)))
        cutoff = time.time() - seconds
        with self.lock:
            rows = self.conn.execute(
                """
                SELECT ts, ollama_cpu, ollama_eval, ds_out,
                       system_cpu, system_ram, system_gpu, vram
                FROM samples WHERE ts >= ? ORDER BY ts ASC
                """,
                (cutoff,),
            ).fetchall()
        if len(rows) > max_points:
            step = max(1, math.ceil(len(rows) / max_points))
            rows = rows[::step]
            if rows and rows[-1][0] < cutoff:
                rows = rows[-max_points:]
        return {
            "t": [round(row[0], 3) for row in rows],
            "ollama_cpu": [round(row[1], 1) for row in rows],
            "ollama_eval": [int(row[2]) for row in rows],
            "ds_out": [int(row[3]) for row in rows],
            "system_cpu": [round(row[4], 1) for row in rows],
            "system_ram": [round(row[5], 1) for row in rows],
            "system_gpu": [round(row[6], 1) for row in rows],
            "vram": [round(row[7], 1) for row in rows],
        }

    def count(self) -> int:
        with self.lock:
            return int(self.conn.execute("SELECT COUNT(*) FROM samples").fetchone()[0])

    def close(self) -> None:
        with self.lock:
            try:
                self.conn.close()
            except Exception:  # noqa: BLE001
                pass
