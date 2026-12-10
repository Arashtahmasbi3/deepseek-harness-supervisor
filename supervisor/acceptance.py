"""External, hash-guarded acceptance checks.

Acceptance files live under `projects/<name>/acceptance/`, outside the
producer's writable workspace. A changed acceptance file is a security failure:
the producer is not allowed to rewrite the proof of its own work.
"""

from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime
from pathlib import Path

from . import evidence


def _iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _hash(payload: dict) -> str:
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class AcceptanceStore:
    def __init__(self, project):
        self.project = project
        self.dir = Path(project.dir) / "acceptance"
        self.path = self.dir / "index.json"
        self.data = self._load()

    def _load(self) -> dict:
        try:
            value = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            value = {}
        if not isinstance(value, dict) or not isinstance(value.get("steps"), dict):
            value = {"version": 1, "steps": {}, "created_at": _iso()}
        value.setdefault("steps", {})
        return value

    def _save(self) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)

    def step_path(self, step_id: str) -> Path:
        return self.dir / f"{step_id}.json"

    def sync(self, steps: list[dict]) -> dict:
        """Write acceptance snapshots for all steps (called at plan write)."""
        self.dir.mkdir(parents=True, exist_ok=True)
        for raw in steps:
            step_id = str(raw.get("id") or "")
            if not step_id:
                continue
            payload = {
                "step_id": step_id,
                "acceptance": list(raw.get("acceptance") or []),
                "checks": list(raw.get("checks") or []),
                "command": str(raw.get("command") or ""),
                "file_scope": list(raw.get("file_scope") or []),
                "synced_at": _iso(),
            }
            payload["sha"] = _hash(payload)
            self.step_path(step_id).write_text(
                json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            self.data["steps"][step_id] = {"sha": payload["sha"],
                                           "path": str(self.step_path(step_id)),
                                           "synced_at": payload["synced_at"]}
        self.data["synced_at"] = _iso()
        self._save()
        return self.data

    def checks_for(self, step) -> tuple[list[dict], str]:
        """Return (checks, error). Legacy plans fall back to plan checks."""
        path = self.step_path(str(step.id))
        if not path.is_file():
            return list(step.checks or []), ""
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            return [], f"acceptance file unreadable: {exc}"
        provided = str(payload.get("sha") or "")
        body = {k: payload.get(k) for k in ("step_id", "acceptance", "checks",
                                            "command", "file_scope", "synced_at")}
        if not provided or _hash(body) != provided:
            return [], "acceptance file hash mismatch (tampered or incomplete)"
        indexed = (self.data.get("steps") or {}).get(str(step.id)) or {}
        if indexed.get("sha") and indexed["sha"] != provided:
            return [], "acceptance index mismatch (file replaced)"
        return list(payload.get("checks") or []), ""


def run_checks(project, workspace: Path, step, values: dict | None = None) -> list[dict]:
    checks, error = AcceptanceStore(project).checks_for(step)
    if error:
        return [{"name": "acceptance-integrity", "ok": False, "detail": error}]
    return evidence.run_checks(workspace, type("StepView", (), {
        "checks": checks, "id": step.id,
    })(), values)
