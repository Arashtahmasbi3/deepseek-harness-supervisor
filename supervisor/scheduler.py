"""Persistent project task queue and scheduler.

This is deliberately separate from `watch`:

* `watch` audits a project whose work was done by someone else.
* the scheduler owns *execution*: it dequeues a project, runs `Supervisor.run`
  under the cross-process project lock, retries transient failures with
  backoff, and persists the queue across restarts.

The queue is a JSON document (`logs/scheduler.json`) with one task per project
execution. Task statuses:

    pending -> running -> completed | failed | cancelled | blocked
                    \\-> retry_wait -> running
    running (after a crash) -> interrupted -> retry_wait | failed

A dependency is complete only when the prerequisite task is `completed`.
"""

from __future__ import annotations

import json
import os
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path

from .locks import ProjectBusy, ProjectLockManager
from .settings import Project

TERMINAL = {"completed", "failed", "cancelled", "blocked", "skipped"}
RUNNING = "running"
PENDING = "pending"
RETRY = "retry_wait"


def _now() -> float:
    return time.time()


def _iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        import psutil

        return bool(psutil.pid_exists(pid))
    except Exception:  # noqa: BLE001
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False


class TaskScheduler:
    def __init__(
        self,
        root: Path | None = None,
        path: Path | None = None,
        max_concurrency: int = 1,
        backoff_base_s: float = 5.0,
        backoff_max_s: float = 300.0,
        stuck_after_s: float = 180.0,
        runner=None,
    ):
        self.root = Path(root) if root else Path(__file__).resolve().parents[1]
        self.path = Path(path) if path else self.root / "logs" / "scheduler.json"
        self.backoff_base_s = max(0.0, float(backoff_base_s))
        self.backoff_max_s = max(self.backoff_base_s, float(backoff_max_s))
        self.stuck_after_s = max(0.0, float(stuck_after_s))
        self.lock = threading.RLock()
        self._threads: dict[str, threading.Thread] = {}
        self._supervisors: dict[str, object] = {}
        self._stop = threading.Event()
        self.data = self._load()
        self.data["max_concurrency"] = max(1, int(max_concurrency))
        self.runner = runner or self._default_runner
        self.lock_manager = ProjectLockManager(root=self.root)
        changed = self.recover_stuck()
        if changed:
            self._save()

    # ---------- persistence ----------
    def _fresh(self) -> dict:
        return {
            "version": 1,
            "paused": False,
            "max_concurrency": 1,
            "tasks": {},
            "events": [],
            "created_at": _iso(),
        }

    def _load(self) -> dict:
        try:
            value = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return self._fresh()
        if not isinstance(value, dict) or not isinstance(value.get("tasks"), dict):
            return self._fresh()
        value.setdefault("paused", False)
        value.setdefault("max_concurrency", 1)
        value.setdefault("events", [])
        return value

    def _save(self) -> None:
        with self.lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.data["updated_at"] = _iso()
            tmp = self.path.with_name(self.path.name + ".tmp")
            tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, self.path)

    def _event(self, kind: str, task: dict | None = None, detail: str = "") -> None:
        entry = {
            "ts": _iso(),
            "event": kind,
            "task": (task or {}).get("id"),
            "project": (task or {}).get("project"),
            "status": (task or {}).get("status"),
            "detail": str(detail)[:300],
        }
        self.data.setdefault("events", []).append(entry)
        self.data["events"] = self.data["events"][-500:]
        try:
            path = self.root / "logs" / "scheduler-events.jsonl"
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except OSError:
            pass

    # ---------- queue operations ----------
    def tasks(self) -> list[dict]:
        with self.lock:
            return [dict(task) for task in self.data["tasks"].values()]

    def get(self, task_id: str) -> dict | None:
        with self.lock:
            task = self.data["tasks"].get(task_id)
            return dict(task) if task else None

    def enqueue(
        self,
        project: str,
        *,
        priority: int = 0,
        depends_on: list[str] | None = None,
        mode: str = "run",
        max_attempts: int = 2,
        dedupe_key: str = "",
        force: bool = False,
    ) -> dict:
        config = self.root / "projects" / project / "config.json"
        if not config.is_file():
            raise ValueError(f"unknown project: {project}")
        try:
            cfg = json.loads(config.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            raise ValueError(f"invalid project config: {exc}") from exc
        if cfg.get("enabled", True) is False:
            raise ValueError(f"project disabled: {project}")
        from . import intake

        block = intake.gate(Project(project, root=self.root))
        if block:
            raise ValueError(block)
        deps = list(depends_on or [])
        with self.lock:
            unknown = [dep for dep in deps if dep not in self.data["tasks"]]
            if unknown:
                raise ValueError("unknown dependency: " + ", ".join(unknown))
            key = dedupe_key or f"{project}:{mode}"
            for task in self.data["tasks"].values():
                if task.get("dedupe_key") != key:
                    continue
                if task.get("status") in {PENDING, RUNNING, RETRY}:
                    return {**task, "existing": True}
                if task.get("status") == "completed" and not force:
                    return {**task, "already_completed": True}
            task = {
                "id": "t-" + uuid.uuid4().hex[:10],
                "project": project,
                "mode": mode,
                "priority": int(priority),
                "status": PENDING,
                "depends_on": deps,
                "attempts": 0,
                "max_attempts": max(1, int(max_attempts)),
                "created_at": _iso(),
                "created_epoch": _now(),
                "updated_at": _iso(),
                "not_before": 0.0,
                "started_at": None,
                "finished_at": None,
                "owner_pid": 0,
                "run_id": "",
                "heartbeat_at": 0.0,
                "cancel_requested": False,
                "last_error": "",
                "result": {},
                "dedupe_key": key,
            }
            self.data["tasks"][task["id"]] = task
            self._event("enqueued", task, f"priority={priority} deps={deps}")
            self._save()
            return dict(task)

    def pause(self) -> None:
        with self.lock:
            self.data["paused"] = True
            self._event("paused", None, "queue paused")
            self._save()

    def resume(self) -> None:
        with self.lock:
            self.data["paused"] = False
            self._event("resumed", None, "queue resumed")
            self._save()

    def set_max_concurrency(self, value: int) -> None:
        with self.lock:
            self.data["max_concurrency"] = max(1, int(value))
            self._save()

    def cancel(self, task_id: str) -> bool:
        with self.lock:
            task = self.data["tasks"].get(task_id)
            if not task:
                return False
            if task["status"] in {"pending", RETRY}:
                task["status"] = "cancelled"
                task["cancel_requested"] = True
                task["finished_at"] = _iso()
                self._event("cancelled", task, "cancelled before start")
                self._save()
                return True
            if task["status"] == RUNNING:
                task["cancel_requested"] = True
                supervisor = self._supervisors.get(task_id)
                if supervisor is not None:
                    try:
                        supervisor.abort_flag.set()
                    except Exception:  # noqa: BLE001
                        pass
                self._event("cancel_requested", task, "cooperative stop requested")
                self._save()
                return True
            return False

    def status(self) -> dict:
        with self.lock:
            counts: dict[str, int] = {}
            for task in self.data["tasks"].values():
                counts[task["status"]] = counts.get(task["status"], 0) + 1
            return {
                "paused": bool(self.data.get("paused")),
                "max_concurrency": int(self.data.get("max_concurrency") or 1),
                "active": sum(1 for t in self._threads.values() if t.is_alive()),
                "counts": counts,
                "tasks": [dict(t) for t in self.data["tasks"].values()],
                "events": list(self.data.get("events") or [])[-20:],
            }

    # ---------- scheduling ----------
    def _backoff(self, attempts: int) -> float:
        return min(self.backoff_max_s, self.backoff_base_s * (2 ** max(0, attempts - 1)))

    def _active_count(self) -> int:
        return sum(1 for task in self.data["tasks"].values() if task["status"] == RUNNING)

    def _dependency_state(self, task: dict) -> tuple[bool, str]:
        for dep_id in task.get("depends_on") or []:
            dep = self.data["tasks"].get(dep_id)
            if not dep:
                return False, f"missing dependency {dep_id}"
            if dep["status"] == "completed":
                continue
            if dep["status"] in {"failed", "cancelled", "blocked", "skipped"}:
                return False, f"dependency {dep_id} is {dep['status']}"
            return False, ""
        return True, ""

    def tick(self) -> list[str]:
        with self.lock:
            self.recover_stuck(save=False)
            if self.data.get("paused"):
                self._save()
                return []
            now = _now()
            for task in self.data["tasks"].values():
                if task["status"] not in {PENDING, RETRY}:
                    continue
                ok, reason = self._dependency_state(task)
                if not ok and reason:
                    task["status"] = "blocked"
                    task["last_error"] = reason
                    task["finished_at"] = _iso()
                    self._event("blocked", task, reason)
            ready = [
                task for task in self.data["tasks"].values()
                if task["status"] in {PENDING, RETRY}
                and float(task.get("not_before") or 0) <= now
                and self._dependency_state(task)[0]
            ]
            ready.sort(key=lambda t: (-int(t.get("priority") or 0),
                                      float(t.get("created_epoch") or 0), t["id"]))
            started = []
            limit = int(self.data.get("max_concurrency") or 1)
            while ready and self._active_count() < limit:
                task = ready.pop(0)
                if task["status"] == RUNNING:
                    continue
                # Do not start a project that a manual run/loop/watch already
                # owns. The project lock is the same one Supervisor uses.
                holder = self.lock_manager.holder(
                    self.root / "projects" / (task.get("project") or "")
                )
                if holder and holder.get("alive"):
                    task["not_before"] = now + 1.0
                    self._event("deferred_locked", task,
                                f"locked by pid {holder.get('owner_pid')}")
                    continue
                task["status"] = RUNNING
                task["attempts"] = int(task.get("attempts") or 0) + 1
                task["started_at"] = _iso()
                task["finished_at"] = None
                task["owner_pid"] = os.getpid()
                task["run_id"] = uuid.uuid4().hex
                task["heartbeat_at"] = now
                task["last_error"] = ""
                self._event("started", task, f"attempt {task['attempts']}")
                thread = threading.Thread(target=self._run_task, args=(task["id"],),
                                          name=f"scheduler-{task['id']}", daemon=True)
                self._threads[task["id"]] = thread
                thread.start()
                started.append(task["id"])
            self._save()
            return started

    def _run_task(self, task_id: str) -> None:
        stop = threading.Event()

        def heartbeat() -> None:
            while not stop.wait(5.0):
                with self.lock:
                    task = self.data["tasks"].get(task_id)
                    if not task or task["status"] != RUNNING:
                        return
                    task["heartbeat_at"] = _now()
                    self._save()

        beat = threading.Thread(target=heartbeat, name=f"hb-{task_id}", daemon=True)
        beat.start()
        result: dict
        try:
            with self.lock:
                task = dict(self.data["tasks"].get(task_id) or {})
                cancelled = bool(task.get("cancel_requested"))
            if cancelled:
                result = {"ok": False, "phase": "cancelled", "transient": False,
                          "message": "cancel requested before execution"}
            else:
                result = self.runner(task)
                if not isinstance(result, dict):
                    result = {"ok": False, "phase": "error", "transient": True,
                              "message": "runner returned no result"}
        except ProjectBusy as exc:
            result = {"ok": False, "phase": "busy", "transient": True, "message": str(exc)}
        except Exception as exc:  # noqa: BLE001 - one task must not kill the scheduler
            result = {"ok": False, "phase": "error", "transient": True,
                      "message": f"{type(exc).__name__}: {exc}"}
        except SystemExit as exc:
            result = {"ok": False, "phase": "error", "transient": False,
                      "message": f"SystemExit: {exc}"}
        finally:
            stop.set()
            beat.join(timeout=1.0)
        self._finish(task_id, result)

    def _finish(self, task_id: str, result: dict) -> None:
        with self.lock:
            task = self.data["tasks"].get(task_id)
            if not task:
                return
            self._threads.pop(task_id, None)
            self._supervisors.pop(task_id, None)
            task["finished_at"] = _iso()
            task["owner_pid"] = 0
            task["run_id"] = ""
            task["result"] = {
                "phase": result.get("phase"),
                "ok": bool(result.get("ok")),
                "message": str(result.get("message") or "")[:500],
            }
            if task.get("cancel_requested"):
                task["status"] = "cancelled"
                task["last_error"] = "cancelled"
                self._event("cancelled", task, task["result"]["message"])
            elif result.get("ok") and result.get("phase") == "done":
                task["status"] = "completed"
                task["last_error"] = ""
                self._event("completed", task, task["result"]["message"])
            elif result.get("transient") and int(task.get("attempts") or 0) < int(task.get("max_attempts") or 1):
                task["status"] = RETRY
                task["not_before"] = _now() + self._backoff(int(task.get("attempts") or 1))
                task["last_error"] = str(result.get("message") or result.get("phase") or "transient error")[:500]
                self._event("retry_wait", task,
                            f"attempt {task.get('attempts')} next in {task['not_before'] - _now():.1f}s")
            else:
                task["status"] = "failed"
                task["last_error"] = str(result.get("message") or result.get("phase") or "failed")[:500]
                self._event("failed", task, task["last_error"])
            self._save()

    def recover_stuck(self, save: bool = True) -> bool:
        changed = False
        now = _now()
        with self.lock:
            for task in self.data["tasks"].values():
                if task.get("status") != RUNNING:
                    continue
                tid = task["id"]
                thread = self._threads.get(tid)
                if thread is not None and thread.is_alive() and task.get("owner_pid") == os.getpid():
                    continue
                holder = self.lock_manager.holder(
                    self.root / "projects" / (task.get("project") or "")
                )
                holder_alive = bool(holder and holder.get("alive"))
                owner_alive = _pid_alive(int(task.get("owner_pid") or 0))
                heartbeat = float(task.get("heartbeat_at") or 0)
                fresh = heartbeat and (now - heartbeat) <= self.stuck_after_s
                same_process_orphan = (
                    int(task.get("owner_pid") or 0) == os.getpid()
                    and (thread is None or not thread.is_alive())
                )
                if not same_process_orphan and (holder_alive or (owner_alive and fresh)):
                    # Another scheduler/worker is genuinely still running it.
                    continue
                task["owner_pid"] = 0
                task["run_id"] = ""
                changed = True
                if task.get("cancel_requested"):
                    task["status"] = "cancelled"
                    task["finished_at"] = _iso()
                    self._event("recovered_cancelled", task, "owner disappeared")
                elif int(task.get("attempts") or 0) < int(task.get("max_attempts") or 1):
                    task["status"] = RETRY
                    task["not_before"] = now + self._backoff(int(task.get("attempts") or 1))
                    task["last_error"] = "interrupted before completion"
                    self._event("recovered_retry", task, task["last_error"])
                else:
                    task["status"] = "failed"
                    task["finished_at"] = _iso()
                    task["last_error"] = "interrupted before completion"
                    self._event("recovered_failed", task, task["last_error"])
        if changed and save:
            self._save()
        return changed

    # ---------- execution ----------
    def wait_idle(self, timeout: float = 300.0) -> bool:
        deadline = time.time() + max(0.0, timeout)
        while time.time() < deadline:
            with self.lock:
                alive = [t for t in self._threads.values() if t.is_alive()]
            if not alive:
                return True
            alive[0].join(timeout=min(0.2, max(0.01, deadline - time.time())))
        return False

    def drain(self, timeout: float = 300.0) -> dict:
        deadline = time.time() + max(0.0, timeout)
        while time.time() < deadline:
            if self.data.get("paused"):
                if self._active_count() == 0:
                    break
                self.wait_idle(timeout=max(0.5, min(2.0, deadline - time.time())))
                continue
            started = self.tick()
            if started:
                self.wait_idle(timeout=max(1.0, deadline - time.time()))
                continue
            with self.lock:
                running = self._active_count()
                waiting = any(
                    t["status"] in {PENDING, RETRY}
                    and float(t.get("not_before") or 0) <= _now()
                    and self._dependency_state(t)[0]
                    for t in self.data["tasks"].values()
                )
            if not running and not waiting:
                break
            time.sleep(0.1)
        return self.status()

    def _default_runner(self, task: dict) -> dict:
        from .settings import Project
        from .runner import Supervisor

        project = Project(task.get("project") or "", root=self.root)
        if not project.cfg.get("enabled", True):
            return {"ok": False, "phase": "disabled", "transient": False,
                    "message": "project disabled"}
        try:
            supervisor = Supervisor(project, lock=True, mode="scheduler")
        except ProjectBusy as exc:
            return {"ok": False, "phase": "busy", "transient": True, "message": str(exc)}
        self._supervisors[task["id"]] = supervisor
        if task.get("cancel_requested"):
            supervisor.abort_flag.set()
        try:
            supervisor.run()
            snap = supervisor.snapshot()
        finally:
            self._supervisors.pop(task["id"], None)
        phase = str(snap.get("phase") or "")
        message = str(snap.get("message") or "")
        transient = phase == "error" or (
            phase == "blocked" and ("داور" in message or "judge" in message.lower())
        )
        return {"ok": phase == "done", "phase": phase, "transient": transient,
                "message": message, "snapshot": snap}
