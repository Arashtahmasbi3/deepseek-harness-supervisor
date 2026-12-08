"""Conservative project observer.

`loop` is a single manual tick. This watcher turns it into a background
observer without hammering the judge:

- it only considers projects with a non-passed, non-blocked step,
- it waits for the workspace fingerprint to settle before ticking,
- it ticks a given fingerprint at most once (unless the judge was unavailable),
- it never ticks while the judge is down (preflight would only mark the step
  `unreviewed` and spam the ledger).

The first observation of a workspace waits `settle` seconds, so a half-written
file is not audited as a failed attempt.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path

from . import guard, loop
from .plan import load_plan
from .settings import ROOT, Project, available_projects
from .state import STEPS_BLOCKED, STEPS_PASSED

LOGS = ROOT / "logs"
STATE_PATH = LOGS / "watch.json"
LOCK_PATH = LOGS / "watch.pid"
IGNORED = {".git", "__pycache__", ".pytest_cache", "node_modules", ".venv", "venv"}


def fingerprint(workspace: Path) -> str:
    """Cheap, stable fingerprint of the artifact files (not git internals)."""
    digest = hashlib.sha256()
    try:
        paths = sorted(workspace.rglob("*"))
    except OSError:
        return "missing"
    for path in paths:
        if any(part in IGNORED for part in path.parts):
            continue
        try:
            if not path.is_file():
                continue
            stat = path.stat()
        except OSError:
            continue
        digest.update(str(path.relative_to(workspace)).encode("utf-8", "replace"))
        digest.update(b"\0")
        digest.update(str(stat.st_size).encode())
        digest.update(b"\0")
        digest.update(str(stat.st_mtime_ns).encode())
    return digest.hexdigest()[:20]


def _load_state() -> dict:
    try:
        return json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"projects": {}}


def _save_state(state: dict) -> None:
    LOGS.mkdir(parents=True, exist_ok=True)
    tmp = STATE_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(STATE_PATH)


def _statuses(project) -> dict:
    """Read state.json without constructing a Store (which writes on init)."""
    path = project.state_dir / "state.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {
        str(key): str((value or {}).get("status") or "")
        for key, value in (data.get("steps") or {}).items()
        if isinstance(value, dict)
    }


def _first_open_step(project):
    _, steps = load_plan(project)
    statuses = _statuses(project)
    for step in steps:
        status = statuses.get(step.id, "pending")
        if status == STEPS_PASSED:
            continue
        if status == STEPS_BLOCKED:
            return None, "blocked"
        return step, status
    return None, "done"


def _judge_model(project, fallback: str = "") -> str:
    return str(project.section("judge").get("model") or fallback or "qwen3:4b")


def observe_project(
    project,
    state: dict,
    settle: float = 8.0,
    default_model: str = "",
    force: bool = False,
) -> dict | None:
    """Return a tick summary when this project is ready to be observed."""
    step, status = _first_open_step(project)
    if step is None:
        return None

    model = _judge_model(project, default_model)
    record = state.setdefault("projects", {}).setdefault(project.name, {})
    now = time.time()

    judge_cfg = project.section("judge")
    if not judge_cfg.get("enabled", True):
        return None
    if not force and judge_cfg.get("require_model", True):
        ready, detail = guard.is_ready(model, timeout=3.0)
        if not ready:
            if record.get("status") != "judge_unavailable":
                print(f"[watch] {project.name}: judge unavailable — {detail}")
            record["status"] = "judge_unavailable"
            record["judge_detail"] = detail
            record["checked_at"] = now
            return None

    current = fingerprint(project.workspace)
    if record.get("fingerprint") != current:
        record["fingerprint"] = current
        record["changed_at"] = now
        record["status"] = "seen"
        return None

    if not force:
        if now - float(record.get("changed_at") or now) < settle:
            return None
        if record.get("ticked_fingerprint") == current and record.get("status") != "judge_unavailable":
            return None

    print(f"[watch] {project.name}: ticking {step.id} ({status}) fp={current}")
    summary = loop.tick(project)
    record["ticked_fingerprint"] = current
    record["ticked_at"] = time.time()
    record["step"] = step.id
    record["status"] = (
        "done" if summary.get("done")
        else "blocked" if summary.get("blocked")
        else "unreviewed" if summary.get("unreviewed")
        else "passed" if summary.get("passed")
        else "failed"
    )
    record["summary"] = {
        key: summary.get(key)
        for key in ("step", "passed", "verdict", "blocked_by", "error", "machine_ok")
        if key in summary
    }
    _save_state(state)
    return summary


def watch(
    interval: float = 15.0,
    once: bool = False,
    project_name: str = "",
    settle: float = 8.0,
    model: str = "",
    force: bool = False,
) -> int:
    interval = max(5.0, float(interval))
    settle = max(0.0, float(settle))
    if not _acquire_lock():
        return 1
    state = _load_state()
    print(f"[watch] observing projects every {interval:.0f}s (settle {settle:.0f}s)")
    try:
        while True:
            names = [project_name] if project_name else available_projects()
            notes = []
            for name in names:
                try:
                    project = Project(name)
                    if not project.cfg.get("enabled", True):
                        continue
                    summary = observe_project(
                        project, state, settle=settle, default_model=model, force=force
                    )
                    if summary:
                        notes.append(f"{name}:{summary.get('step') or 'done'}")
                except SystemExit:
                    continue
                except Exception as exc:  # noqa: BLE001 - the observer must keep running
                    print(f"[watch] {name}: error {exc}")
            _save_state(state)
            if once:
                print(f"[watch] one pass done ({', '.join(notes) or 'nothing to do'})")
                return 0
            time.sleep(interval)
    finally:
        try:
            if LOCK_PATH.is_file() and LOCK_PATH.read_text(encoding="utf-8").strip() == str(os.getpid()):
                LOCK_PATH.unlink()
        except OSError:
            pass


def _acquire_lock() -> bool:
    if LOCK_PATH.is_file():
        try:
            pid = int(LOCK_PATH.read_text(encoding="utf-8").strip() or "0")
        except ValueError:
            pid = 0
        if pid > 0:
            try:
                import psutil

                if pid != os.getpid() and psutil.pid_exists(pid):
                    print(f"[watch] another watcher is running (pid {pid})")
                    return False
            except Exception:  # noqa: BLE001
                pass
    LOGS.mkdir(parents=True, exist_ok=True)
    LOCK_PATH.write_text(str(os.getpid()), encoding="utf-8")
    return True
