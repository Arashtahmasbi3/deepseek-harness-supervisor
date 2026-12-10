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
ALLOWED_TRANSITIONS = {
    STEPS_PENDING: {STEPS_RUNNING, STEPS_FAILED, STEPS_BLOCKED, STEPS_PENDING,
                     STEPS_PASSED, STEPS_UNREVIEWED},
    STEPS_RUNNING: {STEPS_RUNNING, STEPS_PASSED, STEPS_FAILED, STEPS_BLOCKED,
                    STEPS_UNREVIEWED, STEPS_PENDING},
    STEPS_FAILED: {STEPS_RUNNING, STEPS_FAILED, STEPS_BLOCKED, STEPS_PENDING},
    STEPS_UNREVIEWED: {STEPS_RUNNING, STEPS_UNREVIEWED, STEPS_BLOCKED, STEPS_PENDING},
    STEPS_BLOCKED: {STEPS_PENDING, STEPS_RUNNING, STEPS_BLOCKED},
    STEPS_PASSED: {STEPS_PENDING, STEPS_PASSED},
}


class StateTransitionError(ValueError):
    pass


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
        if self.data is not None and not isinstance(self.data, dict):
            self.data = None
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
            "busy": None,
            "steps": {
                s.id: {
                    "id": s.id,
                    "title": s.title,
                    "instruction": s.instruction,
                    "acceptance": s.acceptance,
                    "status": STEPS_PENDING,
                    "attempts": 0,
                    "producer_attempts": 0,
                    "review_attempts": 0,
                    "verdict": None,
                    "confidence": None,
                    "reason": "",
                    "gaps": [],
                    "checks": [],
                    "started_at": None,
                    "finished_at": None,
                    "status_changed_at": now(),
                    "commit": None,
                    "duration_s": None,
                    "executor_exit": None,
                    "last_attempt": None,
                    "attempts_history": [],
                    "review_pending": False,
                    "blocked_reason": "",
                    "session_continued": None,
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
            "transitions": [],
            "archived_steps": {},
            "session_recoveries": [],
        }

    def _load(self):
        if not self.file.is_file():
            return None
        try:
            return json.loads(self.file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def _reconcile(self, steps: list) -> None:
        """Keep the persisted step list in sync with plan.json.

        A removed step is archived (keeping its last state) instead of silently
        becoming an orphan `blocked` row: counts stay equal to plan length and
        the audit trail keeps why it disappeared. A redefined step is reset to
        `pending` but keeps its attempt history.
        """
        order = [s.id for s in steps]
        persisted = self.data.get("steps", {})
        if not isinstance(persisted, dict):
            persisted = {}
        archived = self.data.setdefault("archived_steps", {})
        if not isinstance(archived, dict):
            archived = {}
            self.data["archived_steps"] = archived
        transitions = self.data.setdefault("transitions", [])
        if not isinstance(transitions, list):
            transitions = []
            self.data["transitions"] = transitions
        defaults = {
            "attempts": 0,
            "producer_attempts": 0,
            "review_attempts": 0,
            "verdict": None,
            "confidence": None,
            "reason": "",
            "gaps": [],
            "checks": [],
            "started_at": None,
            "finished_at": None,
            "status_changed_at": now(),
            "commit": None,
            "duration_s": None,
            "executor_exit": None,
            "last_attempt": None,
            "attempts_history": [],
            "review_pending": False,
            "blocked_reason": "",
            "session_continued": None,
        }
        merged = {}
        for step in steps:
            existing = persisted.get(step.id)
            if existing and not isinstance(existing, dict):
                existing = None
            if existing and existing.get("instruction") != step.instruction:
                history = list(existing.get("attempts_history") or [])
                history.append(
                    {
                        "ts": now(),
                        "event": "definition_changed",
                        "previous_instruction": str(existing.get("instruction") or "")[:400],
                    }
                )
                existing.update(
                    {
                        "status": STEPS_PENDING,
                        "attempts": 0,
                        "producer_attempts": 0,
                        "review_attempts": 0,
                        "verdict": None,
                        "confidence": None,
                        "reason": "",
                        "gaps": [],
                        "checks": [],
                        "started_at": None,
                        "finished_at": None,
                        "status_changed_at": now(),
                        "commit": None,
                        "duration_s": None,
                        "executor_exit": None,
                        "last_attempt": None,
                        "attempts_history": history[-20:],
                        "review_pending": False,
                        "blocked_reason": "",
                        "session_continued": None,
                    }
                )
                transitions.append(
                    {"ts": now(), "step": step.id, "status": STEPS_PENDING,
                     "reason": "definition_changed"}
                )
            merged[step.id] = existing or {
                "id": step.id,
                "title": step.title,
                "instruction": step.instruction,
                "acceptance": step.acceptance,
                "status": STEPS_PENDING,
                **defaults,
            }
            legacy_producer = bool(existing and "producer_attempts" not in existing)
            for key, value in defaults.items():
                merged[step.id].setdefault(key, value)
            if legacy_producer:
                # Backward compatibility: older state had only `attempts`.
                merged[step.id]["producer_attempts"] = int(existing.get("attempts") or 0)
                merged[step.id]["attempts"] = max(
                    merged[step.id]["producer_attempts"], merged[step.id].get("review_attempts", 0)
                )
            merged[step.id]["title"] = step.title
            merged[step.id]["instruction"] = step.instruction
            merged[step.id]["acceptance"] = step.acceptance
            merged[step.id]["aspects"] = getattr(step, "aspects", []) or []

        for step_id, old in persisted.items():
            if step_id in merged:
                continue
            old = old if isinstance(old, dict) else {}
            archived[step_id] = {
                "id": step_id,
                "title": old.get("title") or "",
                "instruction": old.get("instruction") or "",
                "last_status": old.get("status") or STEPS_PENDING,
                "last_attempt": old.get("last_attempt"),
                "commit": old.get("commit"),
                "archived_at": now(),
                "reason": "removed_from_plan",
            }
            transitions.append(
                {"ts": now(), "step": step_id, "status": "archived", "reason": "removed_from_plan"}
            )
        self.data["steps"] = {sid: merged[sid] for sid in order}
        if len(transitions) > 500:
            self.data["transitions"] = transitions[-500:]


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

    # ---------- atomic transitions ----------
    def transition(self, step_id: str, status: str, **fields) -> dict | None:
        """Atomically set a step status, append history, and persist.

        Callers should use this for every *state* change that matters (running,
        passed, failed, blocked, unreviewed). It writes state.json once and
        keeps a bounded ordered history so a crash cannot leave a status change
        without a record.
        """
        with self.lock:
            step = self.data.get("steps", {}).get(step_id)
            if not isinstance(step, dict):
                return None
            current = step.get("status") or STEPS_PENDING
            allowed = ALLOWED_TRANSITIONS.get(current)
            if allowed is not None and status not in allowed:
                raise StateTransitionError(
                    f"invalid step transition {step_id}: {current} -> {status}"
                )
            step["status"] = status
            step["status_changed_at"] = now()
            for key, value in fields.items():
                step[key] = value
            entry = {"ts": now(), "step": step_id, "status": status}
            if fields.get("reason"):
                entry["reason"] = str(fields["reason"])[:300]
            self.data.setdefault("transitions", []).append(entry)
            self.data["transitions"] = self.data["transitions"][-500:]
            self.save()
            return step

    def record_attempt(self, step_id: str, record: dict) -> None:
        """Attach an immutable attempt record to a step (last + bounded history)."""
        with self.lock:
            step = self.data.get("steps", {}).get(step_id)
            if not isinstance(step, dict):
                return
            record = dict(record)
            record.setdefault("ts", now())
            step["last_attempt"] = record
            history = step.setdefault("attempts_history", [])
            history.append(record)
            step["attempts_history"] = history[-20:]
            self.save()

    def set_busy(self, info: dict) -> None:
        self.data["busy"] = dict(info)
        self.save()

    def clear_busy(self, run_id: str = "") -> None:
        busy = self.data.get("busy")
        if not isinstance(busy, dict):
            return
        if run_id and str(busy.get("run_id") or "") != str(run_id):
            return
        self.data["busy"] = None
        self.save()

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
