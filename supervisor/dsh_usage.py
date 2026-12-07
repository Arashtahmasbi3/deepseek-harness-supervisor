"""Read DeepSeek Harness token usage from the newest v4 session.

DSH stores sessions as a sequence of zstd frames (`session.v4.jsonl.zstd`).
Node is already a project dependency for the harness, so a tiny Node helper
does the decompression and returns only the aggregate JSON.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import time
from pathlib import Path

SESSIONS = Path.home() / ".dsh" / "sessions"
HELPER = Path(__file__).with_name("zstd_usage.js")
_cache: dict = {"key": None, "at": 0.0, "value": None}


def latest_session() -> Path | None:
    if not SESSIONS.is_dir():
        return None
    newest: Path | None = None
    newest_mtime = -1.0
    try:
        for path in SESSIONS.rglob("session.v4.jsonl.zstd"):
            try:
                mtime = path.stat().st_mtime
            except OSError:
                continue
            if mtime > newest_mtime:
                newest, newest_mtime = path, mtime
    except OSError:
        return None
    return newest


def read_usage(path: Path | None = None, force: bool = False, ttl: float = 4.0) -> dict | None:
    target = Path(path) if path else latest_session()
    if target is None or not target.is_file():
        return None
    try:
        stat = target.stat()
    except OSError:
        return None
    key = (str(target), stat.st_mtime_ns, stat.st_size)
    now = time.monotonic()
    if (
        not force
        and _cache["key"] == key
        and now - float(_cache["at"] or 0.0) < ttl
        and _cache["value"] is not None
    ):
        return _cache["value"]

    node = shutil.which("node")
    if not node:
        return None
    try:
        result = subprocess.run(
            [node, str(HELPER), str(target)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
        )
        payload = json.loads((result.stdout or "").strip() or "{}")
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    if not payload.get("ok"):
        return None
    payload["path"] = str(target)
    payload["mtime"] = stat.st_mtime
    _cache.update({"key": key, "at": now, "value": payload})
    return payload
