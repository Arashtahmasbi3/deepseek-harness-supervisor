"""Persistent telemetry history with a 7-day retention window.

Schema v2 separates a *known* DeepSeek output count from an unknown one:
`ds_out` is nullable and `ds_out_quality` records why a row can be trusted.
Migrating an old database creates a timestamped backup, keeps the old table as
`samples_legacy_*`, and marks old rows `legacy-unverified` so the dashboard can
show gaps instead of pretending an inflated number is measured.
"""

from __future__ import annotations

import math
import shutil
import sqlite3
import threading
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / "logs" / "telemetry.sqlite"
SCHEMA_VERSION = 3

SCHEMA = """
CREATE TABLE IF NOT EXISTS samples (
    ts REAL PRIMARY KEY,
    ollama_up INTEGER NOT NULL,
    model_count INTEGER NOT NULL,
    ollama_cpu REAL NOT NULL,
    ollama_eval INTEGER NOT NULL,
    ds_out INTEGER,
    ds_out_quality TEXT NOT NULL DEFAULT 'unknown',
    project TEXT,
    system_cpu REAL NOT NULL,
    system_ram REAL NOT NULL,
    system_gpu REAL NOT NULL,
    vram REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_samples_ts ON samples(ts);
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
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
        self.migration_backup: str | None = None
        self._migrate()
        self._last_ts = 0.0
        self._records = 0
        self.prune()

    # ---------- schema / migration ----------
    def _table_info(self) -> dict:
        try:
            rows = self.conn.execute("PRAGMA table_info(samples)").fetchall()
        except sqlite3.Error:
            return {}
        return {str(row[1]): row for row in rows}

    def _meta(self, key: str) -> str:
        try:
            row = self.conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        except sqlite3.Error:
            return ""
        return str(row[0]) if row else ""

    def set_meta(self, key: str, value: str) -> None:
        with self.lock:
            self.conn.execute(
                "INSERT INTO meta(key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, str(value)),
            )
            self.conn.commit()

    def get_meta(self, key: str, default: str = "") -> str:
        with self.lock:
            return self._meta(key) or default

    def _is_old_schema(self, info: dict) -> bool:
        if not info:
            return False
        ds_out = info.get("ds_out")
        ds_quality = info.get("ds_out_quality")
        # old schema: ds_out NOT NULL (row[3] is notnull flag) or no quality column
        return ds_quality is None or (ds_out is not None and int(ds_out[3] or 0) == 1)

    def _backup(self) -> str:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = self.path.with_name(f"{self.path.name}.bak-{stamp}")
        try:
            dest = sqlite3.connect(str(backup))
            try:
                self.conn.backup(dest)
            finally:
                dest.close()
        except (sqlite3.Error, OSError):
            try:
                shutil.copy2(self.path, backup)
            except OSError:
                return ""
        return str(backup)

    def _migrate(self) -> None:
        info = self._table_info()
        if info and self._is_old_schema(info):
            self.migration_backup = self._backup()
            stamp = int(time.time())
            legacy = f"samples_legacy_{stamp}"
            try:
                self.conn.execute(f"ALTER TABLE samples RENAME TO {legacy}")
                self.conn.execute("DROP INDEX IF EXISTS idx_samples_ts")
                self.conn.executescript(SCHEMA)
                self.conn.execute(
                    f"""
                    INSERT INTO samples
                    (ts, ollama_up, model_count, ollama_cpu, ollama_eval, ds_out,
                     ds_out_quality, project, system_cpu, system_ram, system_gpu, vram)
                    SELECT ts, ollama_up, model_count, ollama_cpu, ollama_eval, ds_out,
                           'legacy-unverified', NULL, system_cpu, system_ram, system_gpu, vram
                    FROM {legacy}
                    """
                )
                self.conn.commit()
            except sqlite3.Error:
                # Leave the database untouched if any step fails.
                self.conn.rollback()
                raise
            self.set_meta("schema_version", str(SCHEMA_VERSION))
            self.set_meta("migrated_at", datetime.now().astimezone().isoformat(timespec="seconds"))
            self.set_meta("migration_backup", self.migration_backup or "")
            self.set_meta("legacy_table", legacy)
        else:
            self.conn.executescript(SCHEMA)
            self.conn.commit()
        # v2 -> v3: add the project association without rebuilding the table.
        info = self._table_info()
        if info and "project" not in info:
            self.migration_backup = self._backup()
            try:
                self.conn.execute("ALTER TABLE samples ADD COLUMN project TEXT")
                self.conn.commit()
            except sqlite3.Error:
                self.conn.rollback()
                raise
            self.set_meta("schema_version", str(SCHEMA_VERSION))
            self.set_meta("migrated_at", datetime.now().astimezone().isoformat(timespec="seconds"))
            self.set_meta("migration_backup", self.migration_backup or "")
        if not self._meta("schema_version"):
            self.set_meta("schema_version", str(SCHEMA_VERSION))

    # ---------- writes ----------
    def record(self, snapshot: dict) -> bool:
        """Insert one scalar sample; unknown DeepSeek usage stays NULL."""
        try:
            ts = _num(snapshot.get("ts"), time.time())
            if ts <= 0 or ts - self._last_ts < 0.4:
                return False
            ollama = snapshot.get("ollama") or {}
            deepseek = snapshot.get("deepseek") or {}
            system = snapshot.get("system") or {}
            tokens = ollama.get("tokens") or {}
            ds_tokens = deepseek.get("tokens")
            known = isinstance(ds_tokens, dict) and deepseek.get("tokens_known") is not False
            ds_out = _int(ds_tokens.get("output")) if known else None
            quality = "measured" if known else "unknown"
            if known and deepseek.get("uncertain"):
                quality = "measured-uncertain"
            project = snapshot.get("project")
            project_id = str((project or {}).get("id") or "") or None
            row = (
                ts,
                1 if ollama.get("up") else 0,
                _int(ollama.get("model_count")),
                _num(ollama.get("cpu_pct")),
                _int(tokens.get("eval")),
                ds_out,
                quality,
                project_id,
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
                     ds_out_quality, project, system_cpu, system_ram, system_gpu, vram)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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

    # ---------- reads ----------
    def series(self, seconds: int = 3600, max_points: int = 1200, project: str | None = None) -> dict:
        seconds = max(60, min(7 * 86400, int(seconds)))
        cutoff = time.time() - seconds
        with self.lock:
            if project:
                rows = self.conn.execute(
                    """
                    SELECT ts, ollama_cpu, ollama_eval,
                           CASE WHEN ds_out_quality IN ('measured', 'rebuilt', 'measured-uncertain')
                                THEN ds_out ELSE NULL END AS ds_out,
                           system_cpu, system_ram, system_gpu, vram,
                           ds_out_quality
                    FROM samples WHERE ts >= ? AND project = ? ORDER BY ts ASC
                    """,
                    (cutoff, project),
                ).fetchall()
            else:
                rows = self.conn.execute(
                    """
                    SELECT ts, ollama_cpu, ollama_eval,
                           CASE WHEN ds_out_quality IN ('measured', 'rebuilt', 'measured-uncertain')
                                THEN ds_out ELSE NULL END AS ds_out,
                           system_cpu, system_ram, system_gpu, vram,
                           ds_out_quality
                    FROM samples WHERE ts >= ? ORDER BY ts ASC
                    """,
                    (cutoff,),
                ).fetchall()
        if len(rows) > max_points:
            step = max(1, math.ceil(len(rows) / max_points))
            rows = rows[::step]
        return {
            "t": [round(row[0], 3) for row in rows],
            "ollama_cpu": [round(row[1], 1) for row in rows],
            "ollama_eval": [int(row[2]) for row in rows],
            "ds_out": [int(row[3]) if row[3] is not None else None for row in rows],
            "system_cpu": [round(row[4], 1) for row in rows],
            "system_ram": [round(row[5], 1) for row in rows],
            "system_gpu": [round(row[6], 1) for row in rows],
            "vram": [round(row[7], 1) for row in rows],
            "ds_out_quality": [row[8] for row in rows],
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
