"""Read DeepSeek Harness token usage from v4 session logs.

A session is a sequence of zstd frames (`session.v4.jsonl.zstd`). The Node
helper decompresses frames and aggregates usage. The Python side resolves the
session that belongs to a project (`state.dsh_session`) and honours the
project's `executor.dsh_home`/`DSH_HOME`.

Nothing here selects "the newest session" for the dashboard. That old fallback
was removed: a usage number without a proven project/session link is not shown
as if it belonged to an active project.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path

HELPER = Path(__file__).with_name("zstd_usage.js")
DEFAULT_HOME = Path.home() / ".dsh"
USE_CUMULATIVE = os.environ.get("DSH_USAGE_MODE", "")
_cache: dict = {"key": None, "at": 0.0, "value": None}


def dsh_home(home: str | os.PathLike | None = None) -> Path:
    value = str(home or os.environ.get("DSH_HOME") or "").strip()
    return Path(value) if value else DEFAULT_HOME


def sessions_dir(home: str | os.PathLike | None = None) -> Path:
    return dsh_home(home) / "sessions"


def find_session(session_id: str, home: str | os.PathLike | None = None) -> Path | None:
    if not session_id:
        return None
    base = sessions_dir(home)
    if not base.is_dir():
        return None
    for candidate in base.glob(f"*/{session_id}"):
        path = candidate / "session.v4.jsonl.zstd"
        if path.is_file():
            return path
    return None


def _node() -> str:
    exe = os.environ.get("DSH_NODE_EXECUTABLE") or os.environ.get("NODE_EXE") or ""
    if exe and Path(exe).is_file():
        return exe
    return shutil.which("node") or ""


def _decode(path: Path, force: bool, ttl: float) -> dict:
    try:
        stat = path.stat()
    except OSError as exc:
        return {"ok": False, "available": False, "error": f"stat failed: {exc}", "path": str(path)}
    key = (str(path), stat.st_mtime_ns, stat.st_size)
    now = time.monotonic()
    if (
        not force
        and _cache["key"] == key
        and now - float(_cache["at"] or 0.0) < ttl
        and _cache["value"] is not None
    ):
        return dict(_cache["value"])

    node = _node()
    if not node:
        return {"ok": False, "available": False, "error": "node executable not found", "path": str(path)}
    env = dict(os.environ)
    if USE_CUMULATIVE:
        env["DSH_USAGE_MODE"] = USE_CUMULATIVE
    try:
        result = subprocess.run(
            [node, str(HELPER), str(path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
            env=env,
        )
        payload = json.loads((result.stdout or "").strip() or "{}")
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        return {"ok": False, "available": False, "error": f"decode failed: {exc}", "path": str(path)}
    if not isinstance(payload, dict) or not payload.get("ok"):
        error = (payload or {}).get("error") if isinstance(payload, dict) else "invalid helper output"
        return {"ok": False, "available": False, "error": str(error or "invalid helper output"), "path": str(path)}
    payload["path"] = str(path)
    payload["mtime"] = stat.st_mtime
    payload["available"] = True
    payload["session_id"] = str(payload.get("session") or path.parent.name)
    raw_tokens = payload.get("tokens") or {}
    payload["tokens"] = {
        "input": int(raw_tokens.get("input") or raw_tokens.get("inputTokens") or 0),
        "output": int(raw_tokens.get("output") or raw_tokens.get("outputTokens") or 0),
        "cache_read": int(raw_tokens.get("cache_read") or raw_tokens.get("cacheRead") or 0),
        "cache_write": int(raw_tokens.get("cache_write") or raw_tokens.get("cacheWrite") or 0),
        "total": int(raw_tokens.get("total") or raw_tokens.get("totalTokens") or 0),
    }
    # A partial final frame is a lower-bound total, not an unknown zero.
    usage = payload.get("usage") or {}
    payload["partial"] = bool(usage.get("partial"))
    payload["uncertain"] = bool(usage.get("uncertain"))
    payload["method"] = str(usage.get("method") or "incremental")
    _cache.update({"key": key, "at": now, "value": payload})
    return dict(payload)


def read_usage(
    path: Path | None = None,
    force: bool = False,
    ttl: float = 4.0,
    *,
    session_id: str = "",
    home: str | os.PathLike | None = None,
) -> dict | None:
    """Return usage for a session, or None when it cannot be decoded.

    Prefer `session_id` + `home`; passing a path is for tests/diagnostics.
    """
    target = Path(path) if path else find_session(session_id, home)
    if target is None or not target.is_file():
        return None
    payload = _decode(target, force=force, ttl=ttl)
    return payload if payload.get("available") else None


def read_usage_ex(
    session_id: str,
    home: str | os.PathLike | None = None,
    force: bool = False,
) -> dict:
    """Project-facing variant: always returns a status object, never a bare None."""
    if not session_id:
        return {"available": False, "error": "project has no dsh_session", "session_id": ""}
    path = find_session(session_id, home)
    if path is None:
        return {
            "available": False,
            "error": f"session {session_id} not found under {sessions_dir(home)}",
            "session_id": session_id,
        }
    return _decode(path, force=force, ttl=4.0)


def aggregate_sessions(paths: list[Path]) -> dict:
    """Aggregate already-decoded session files without double counting."""
    sessions = []
    tokens = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0, "total": 0}
    errors = []
    partial = False
    for path in paths:
        payload = _decode(Path(path), force=False, ttl=4.0)
        if not payload.get("available"):
            errors.append(payload.get("error") or f"unavailable: {path}")
            continue
        sessions.append(payload)
        usage = payload.get("tokens") or {}
        for key in ("input", "output", "cache_read", "cache_write", "total"):
            tokens[key] += int(usage.get(key) or 0)
        partial = partial or bool(payload.get("partial"))
    return {
        "available": bool(sessions),
        "sessions": sessions,
        "session_count": len(sessions),
        "tokens": tokens,
        "partial": partial,
        "uncertain": partial,
        "method": "per-session-sum",
        "errors": errors,
    }
