"""Persistent Session Manager: lifecycle and revision/sequence allocation."""

from __future__ import annotations

import json
import os
import threading
import uuid
from datetime import datetime
from pathlib import Path


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


class SessionManager:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else Path("logs") / "agent-sessions.json"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.data = self._load()

    def _load(self) -> dict:
        try:
            value = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            value = {}
        if not isinstance(value, dict) or not isinstance(value.get("sessions"), dict):
            value = {"version": 1, "sessions": {}}
        value.setdefault("sessions", {})
        return value

    def _save(self) -> None:
        with self.lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_name(self.path.name + ".tmp")
            tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, self.path)

    def create(
        self,
        mission_id: str,
        task_id: str,
        producer: str,
        workspace: str,
        *,
        session_id: str = "",
        status: str = "starting",
        dsh_home: str = "",
        profile: str = "",
    ) -> dict:
        with self.lock:
            sid = session_id or "session-" + uuid.uuid4().hex[:16]
            record = {
                "session_id": sid,
                "mission_id": mission_id,
                "task_id": task_id,
                "producer": producer,
                "workspace": str(workspace),
                "dsh_home": str(dsh_home or ""),
                "profile": str(profile or ""),
                "status": status,
                "revision": 0,
                "sequence": 0,
                "created_at": _now(),
                "updated_at": _now(),
                "last_error": "",
                "last_final": "",
            }
            self.data["sessions"][sid] = record
            self._save()
            return dict(record)

    def get(self, session_id: str) -> dict | None:
        with self.lock:
            record = self.data["sessions"].get(session_id)
            return dict(record) if record else None

    def list(self) -> list[dict]:
        with self.lock:
            return [dict(v) for v in self.data["sessions"].values()]

    def update(self, session_id: str, **fields) -> dict:
        with self.lock:
            record = self.data["sessions"].get(session_id)
            if not record:
                raise KeyError(f"unknown session: {session_id}")
            record.update(fields)
            record["updated_at"] = _now()
            self._save()
            return dict(record)

    def next(self, session_id: str) -> tuple[int, int]:
        """Return (revision, sequence) and increment both atomically."""
        with self.lock:
            record = self.data["sessions"].get(session_id)
            if not record:
                raise KeyError(f"unknown session: {session_id}")
            record["revision"] = int(record.get("revision") or 0) + 1
            record["sequence"] = int(record.get("sequence") or 0) + 1
            record["updated_at"] = _now()
            self._save()
            return int(record["revision"]), int(record["sequence"])

    def close(self, session_id: str, error: str = "") -> dict:
        return self.update(session_id, status="closed", last_error=str(error)[:500])

    def validate_resume(
        self,
        session_id: str,
        *,
        workspace: str | os.PathLike | None = None,
        dsh_home: str = "",
        profile: str = "",
    ) -> tuple[bool, str]:
        """Refuse to resume a Session in a different home/workspace/profile."""
        record = self.get(session_id)
        if not record:
            return False, f"unknown session: {session_id}"
        if workspace:
            expected = Path(record.get("workspace") or ".").resolve()
            actual = Path(workspace).resolve()
            if expected != actual:
                return False, f"workspace mismatch: {actual} != {expected}"
        if dsh_home and record.get("dsh_home") and Path(dsh_home).resolve() != Path(record["dsh_home"]).resolve():
            return False, "DSH_HOME mismatch"
        if profile and record.get("profile") and profile != record["profile"]:
            return False, "profile mismatch"
        return True, ""
