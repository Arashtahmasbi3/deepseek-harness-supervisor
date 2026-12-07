"""Durable state: state.json for the UI, ledger.jsonl for audit."""

from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path

STEPS_PENDING = "pending"
STEPS_RUNNING = "running"
STEPS_PASSED = "passed"
STEPS_FAILED = "failed"
STEPS_BLOCKED = "blocked"
STEPS_UNREVIEWED = "unreviewed"


def now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


class Store:
    def __init__(self, state_dir: Path, project_name: str, goal: str, steps: list):
        self.dir = Path(state_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.file = self.dir / "state.json"
        self.ledger_file = self.dir / "ledger.jsonl"
        self.lock = threading.RLock()
        self.data = self._load()
        if self.data is None and self.file.is_file():
            backup = self.file.with_suffix(".corrupt")
            try:
                os.replace(self.file, backup)
                print(
                    f"[state] WARNING: {self.file.name} was corrupt; "
                    f"backed up to {backup.name} and started fresh"
                )
            except OSError:
                print(f"[state] WARNING: {self.file.name} was corrupt; starting fresh")
        if self.data is None:
            self.data = self._fresh(project_name, goal, steps)
        self._reconcile(steps)
        self.save()

    # ---------- persistence ----------
    def _fresh(self, project_name: str, goal: str, steps: list) -> dict:
        return {
            "project": project_name,
            "goal": goal,
            "phase": "idle",
            "message": "",
            "created_at": now(),
            "updated_at": now(),
            "started_at": None,
            "finished_at": None,
            "current": None,
            "steps": {
                s.id: {
                    "id": s.id,
                    "title": s.title,
                    "instruction": s.instruction,
                    "acceptance": s.acceptance,
                    "status": STEPS_PENDING,
                    "attempts": 0,
                    "verdict": None,
                    "confidence": None,
                    "reason": "",
                    "gaps": [],
                    "checks": [],
                    "started_at": None,
                    "finished_at": None,
                    "commit": None,
                    "duration_s": None,
                    "executor_exit": None,
                }
                for s in steps
            },
            "stats": {
                "executor_calls": 0,
                "judge_calls": 0,
                "blocked_events": 0,
                "input_tokens": 0,
                "output_tokens": 0,
                "cache_tokens": 0,
                "total_tokens": 0,
            },
            "ledger": [],
        }

    def _load(self):
        if not self.file.is_file():
            return None
        try:
            return json.loads(self.file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def _reconcile(self, steps: list) -> None:
        """Keep the persisted step list in sync with plan.json (plan may grow)."""
        order = [s.id for s in steps]
        persisted = self.data.get("steps", {})
        merged = {}
        for step in steps:
            existing = persisted.get(step.id)
            if existing and existing.get("instruction") != step.instruction:
                # The step was redefined in a new plan: its old verdict/commit no
                # longer apply, so reset it instead of silently keeping a pass.
                existing["status"] = STEPS_PENDING
                existing["attempts"] = 0
                existing["verdict"] = None
                existing["confidence"] = None
                existing["reason"] = ""
                existing["gaps"] = []
                existing["commit"] = None
            merged[step.id] = existing or {
                "id": step.id,
                "title": step.title,
                "instruction": step.instruction,
                "acceptance": step.acceptance,
                "status": STEPS_PENDING,
                "attempts": 0,
                "verdict": None,
                "confidence": None,
                "reason": "",
                "gaps": [],
                "checks": [],
                "started_at": None,
                "finished_at": None,
                "commit": None,
                "duration_s": None,
                "executor_exit": None,
            }
            merged[step.id]["title"] = step.title
            merged[step.id]["instruction"] = step.instruction
            merged[step.id]["acceptance"] = step.acceptance
            merged[step.id]["aspects"] = getattr(step, "aspects", []) or []
        for step_id in persisted:
            if step_id not in merged:
                merged[step_id] = persisted[step_id]
                merged[step_id]["status"] = STEPS_BLOCKED
        self.data["steps"] = {sid: merged[sid] for sid in order} | {
            k: v for k, v in merged.items() if k not in order
        }

    def save(self) -> None:
        with self.lock:
            self.data["updated_at"] = now()
            payload = json.dumps(self.data, ensure_ascii=False, indent=2)
            tmp = self.file.with_suffix(".tmp")
            tmp.write_text(payload, encoding="utf-8")
            os.replace(tmp, self.file)

    # ---------- audit ----------
    def log(self, kind: str, text: str, **extra) -> None:
        entry = {"ts": now(), "kind": kind, "text": text}
        entry.update(extra)
        with self.lock:
            self.data.setdefault("ledger", []).append(entry)
            self.data["ledger"] = self.data["ledger"][-200:]
            try:
                with self.ledger_file.open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
            except OSError:
                pass

    # ---------- views ----------
    def set_phase(self, phase: str, message: str = "") -> None:
        self.data["phase"] = phase
        self.data["message"] = message
        self.save()

    def step(self, step_id: str) -> dict:
        return self.data["steps"][step_id]

    def counts(self) -> dict:
        steps = self.data["steps"].values()
        out = {"total": 0, "passed": 0, "failed": 0, "blocked": 0, "pending": 0, "running": 0, "unreviewed": 0}
        for step in steps:
            out["total"] += 1
            status = step.get("status") or STEPS_PENDING
            if status in out:
                out[status] += 1
        return out

    def snapshot(self, meta: dict | None = None, ledger: int = 40) -> dict:
        with self.lock:
            data = json.loads(json.dumps(self.data, ensure_ascii=False))
        data["counts"] = self.counts()
        data["ledger"] = data.get("ledger", [])[-ledger:]
        if meta:
            data.update(meta)
        return data
