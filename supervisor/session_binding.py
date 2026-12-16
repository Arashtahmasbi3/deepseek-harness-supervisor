"""Explicit, read-only binding of a Supervisor project to a DSH UI Session.

DSH owns the Session; Supervisor is an observer. This module never starts an SDK
runtime and never sends ``session/query``. It only resolves the Session directory,
reads its transcript, and records observation metadata under the project state.
"""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

from . import evidence, importer
from .plan import load_plan

BINDING_NAME = "session-binding.json"
OBSERVER_NAME = "session-observer.json"
ERROR_NAME = "session-error.json"
SESSION_ID_RE = re.compile(r"^session-[A-Za-z0-9._-]+$")


class SessionBindingError(RuntimeError):
    """A Session binding is missing, stale, or unsafe."""


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _empty_status() -> dict:
    return {
        "bound": False,
        "mode": "observer",
        "read_only": True,
        "session_id": "",
        "dsh_home": "",
        "session_dir": "",
        "workspace": "",
        "workspace_source": "",
        "profile": "",
        "expected_workspace": "",
        "actual_workspace": "",
        "workspace_state": "unbound",
        "guidance": "",
        "bound_at": "",
        "observed_at": "",
        "observer_age_s": None,
        "stale": False,
        "last_error": "",
        "fingerprint": {},
        "messages": 0,
    }


def _state_dir(project, create: bool = False) -> Path:
    directory = Path(getattr(project, "state_dir", None) or
                     (Path(project.dir) / "state"))
    if create:
        directory.mkdir(parents=True, exist_ok=True)
    return directory


def _binding_path(project) -> Path:
    return _state_dir(project) / BINDING_NAME


def _observer_path(project) -> Path:
    return _state_dir(project) / OBSERVER_NAME


def _error_path(project) -> Path:
    return _state_dir(project) / ERROR_NAME


def record_error(project, message: str, *, expected: str = "",
                 actual: str = "", guidance: str = "") -> dict:
    payload = {
        "version": 1,
        "last_error": str(message)[:1000],
        "expected_workspace": expected or str(Path(project.workspace).resolve()),
        "actual_workspace": actual,
        "guidance": guidance or _workspace_hint(project),
        "at": _now(),
    }
    _state_dir(project, create=True)
    _write_json(_error_path(project), payload)
    return payload


def _clear_error(project) -> None:
    try:
        _error_path(project).unlink()
    except OSError:
        pass


def _read_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _write_json(path: Path, payload: dict) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _validate_session_id(session_id: str) -> str:
    value = str(session_id or "").strip()
    if not value or not SESSION_ID_RE.match(value):
        raise SessionBindingError("invalid DSH session id")
    return value


def _resolve_home(dsh_home: str | None) -> Path:
    home = Path(dsh_home or os.environ.get("DSH_HOME") or (Path.home() / ".dsh"))
    return home.expanduser().resolve()


def _session_cwd(session_dir: Path) -> str:
    """Read the Session's actual cwd from its first persisted record."""
    tmp = Path(tempfile.mkdtemp(prefix="dsh-session-cwd-")) / "export.jsonl"
    try:
        importer.decompress(session_dir, tmp)
        with tmp.open("r", encoding="utf-8", errors="replace") as handle:
            first = handle.readline().strip()
        if first.startswith("{"):
            value = json.loads(first)
            cwd = value.get("cwd")
            if isinstance(cwd, str) and cwd:
                return str(Path(cwd).expanduser().resolve())
    except (Exception, SystemExit):  # noqa: BLE001 - private format; caller may pass --workspace
        pass
    finally:
        try:
            tmp.unlink()
            tmp.parent.rmdir()
        except OSError:
            pass
    return ""


def _same_dir(left: Path | str, right: Path | str) -> bool:
    try:
        a = Path(left).expanduser().resolve()
        b = Path(right).expanduser().resolve()
    except OSError:
        return False
    if a == b:
        return True
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def _workspace_hint(project) -> str:
    return (
        "Select the project workspace in DSH UI "
        f"({Path(project.workspace).resolve()}), then run "
        "`python -m supervisor session bind ...` again."
    )


def bind(project, session_id: str, *, dsh_home: str | None = None,
         workspace: str | None = None, profile: str = "web") -> dict:
    """Bind only when the Session cwd is the project workspace."""
    sid = _validate_session_id(session_id)
    home = _resolve_home(dsh_home)
    sessions = home / "sessions"
    if not sessions.is_dir():
        raise SessionBindingError(f"DSH sessions dir not found: {sessions}")
    try:
        session_dir = importer.find_session(sid, home)
    except SystemExit as exc:
        raise SessionBindingError(str(exc)) from exc
    logs = sorted(session_dir.glob("*.zstd"))
    if not logs:
        raise SessionBindingError(f"session has no readable transcript: {session_dir}")
    actual_workspace = _session_cwd(Path(session_dir))
    if not actual_workspace:
        raise SessionBindingError(
            "cannot determine Session workspace from its transcript; "
            "open the Session in the project workspace"
        )
    project_workspace = Path(project.workspace).expanduser().resolve()
    if not _same_dir(actual_workspace, project_workspace):
        exc = SessionBindingError(
            "Session workspace does not match project workspace: "
            f"{actual_workspace} != {project_workspace}. "
            + _workspace_hint(project)
        )
        exc.expected_workspace = str(project_workspace)
        exc.actual_workspace = str(actual_workspace)
        raise exc
    if workspace and not _same_dir(workspace, project_workspace):
        raise SessionBindingError(
            f"--workspace does not match project workspace: {workspace} != "
            f"{project_workspace}. " + _workspace_hint(project)
        )
    if not project_workspace.is_dir():
        raise SessionBindingError(f"workspace not found: {project_workspace}")
    project_root = Path(project.dir).resolve()
    try:
        project_workspace.relative_to(project_root)
    except ValueError as exc:
        raise SessionBindingError(
            f"workspace must stay inside the project directory: {project_workspace}"
        ) from exc
    payload = {
        "version": 1,
        "mode": "observer",
        "read_only": True,
        "session_id": sid,
        "dsh_home": str(home),
        "session_dir": str(Path(session_dir).resolve()),
        "workspace": str(project_workspace),
        "workspace_source": "session",
        "profile": str(profile or "web"),
        "bound_at": _now(),
    }
    _state_dir(project, create=True)
    _write_json(_binding_path(project), payload)
    _clear_error(project)
    # Keep the display metadata explicit; this is not an import substitute.
    meta_path = Path(project.dir) / "chat.json"
    meta = _read_json(meta_path)
    meta["bound_session"] = sid
    meta["bound_mode"] = "observer"
    meta["bound_at"] = payload["bound_at"]
    _write_json(meta_path, meta)
    return payload


def load(project) -> dict:
    path = _binding_path(project)
    value = _read_json(path)
    if not value:
        raise SessionBindingError("project has no DSH Session binding")
    if value.get("mode") != "observer" or value.get("read_only") is not True:
        raise SessionBindingError("binding is not a read-only observer binding")
    if not value.get("workspace") or not value.get("session_dir"):
        raise SessionBindingError("binding metadata is incomplete; re-bind the Session")
    sid = _validate_session_id(str(value.get("session_id") or ""))
    if sid != value.get("session_id"):
        raise SessionBindingError("invalid bound session id")
    session_dir = Path(str(value.get("session_dir") or ""))
    if not session_dir.is_dir():
        raise SessionBindingError(f"bound session directory is missing: {session_dir}")
    workspace = Path(str(value.get("workspace") or ""))
    try:
        workspace.resolve().relative_to(Path(project.dir).resolve())
    except ValueError as exc:
        raise SessionBindingError(
            f"bound workspace escapes the project directory: {workspace}"
        ) from exc
    return value


def _age_seconds(timestamp: str) -> float | None:
    if not timestamp:
        return None
    try:
        value = datetime.fromisoformat(str(timestamp))
        return max(0.0, (datetime.now().astimezone() - value.astimezone()).total_seconds())
    except (TypeError, ValueError):
        return None


def status(project) -> dict:
    result = _empty_status()
    result["expected_workspace"] = str(Path(project.workspace).resolve())
    result["guidance"] = _workspace_hint(project)
    try:
        binding = load(project)
    except SessionBindingError as exc:
        result["last_error"] = str(exc)
        result["workspace_state"] = "error"
        error_info = _read_json(_error_path(project))
        if error_info:
            result["actual_workspace"] = error_info.get("actual_workspace", "")
            result["guidance"] = error_info.get("guidance") or result["guidance"]
        return result
    observed = _read_json(_observer_path(project))
    error_info = _read_json(_error_path(project))
    observed_at = observed.get("observed_at", "")
    age = _age_seconds(observed_at)
    actual = error_info.get("actual_workspace") or observed.get("actual_workspace") or ""
    expected = error_info.get("expected_workspace") or binding.get("workspace") or result["expected_workspace"]
    last_error = observed.get("last_error") or error_info.get("last_error") or ""
    result.update({
        "bound": True,
        "session_id": binding["session_id"],
        "dsh_home": binding.get("dsh_home", ""),
        "session_dir": binding.get("session_dir", ""),
        "workspace": binding.get("workspace", ""),
        "workspace_source": binding.get("workspace_source", ""),
        "profile": binding.get("profile", ""),
        "expected_workspace": expected,
        "actual_workspace": actual,
        "workspace_state": (
            "mismatch" if actual and not _same_dir(actual, expected)
            else ("error" if last_error else "ok")
        ),
        "guidance": observed.get("guidance") or error_info.get("guidance") or result["guidance"],
        "bound_at": binding.get("bound_at", ""),
        "observed_at": observed_at,
        "observer_age_s": round(age, 1) if age is not None else None,
        "stale": bool(age is not None and age > 600),
        "last_error": last_error,
        "fingerprint": observed.get("fingerprint") or {},
        "messages": int(observed.get("messages") or 0),
    })
    return result


def _fingerprint(session_dir: Path) -> dict:
    log = next(iter(sorted(session_dir.glob("*.zstd"))), None)
    if log is None:
        return {"file": "", "size": 0, "mtime": 0}
    stat = log.stat()
    return {"file": log.name, "size": stat.st_size, "mtime": int(stat.st_mtime)}


def observe_once(project) -> dict:
    """Read the bound transcript and update project display files only."""
    binding = load(project)
    session_dir = Path(binding["session_dir"])
    export_path = Path(project.dir) / "session-export.jsonl"
    observed = {
        "version": 1,
        "mode": "observer",
        "read_only": True,
        "session_id": binding["session_id"],
        "observed_at": _now(),
        "fingerprint": _fingerprint(session_dir),
        "messages": 0,
        "last_error": "",
    }
    current_workspace = _session_cwd(session_dir)
    if not current_workspace or not _same_dir(current_workspace, binding["workspace"]):
        if not current_workspace:
            observed["last_error"] = (
                "Session transcript/workspace cannot be verified (no readable workspace "
                "record); if the transcript is corrupt or incomplete, repair or reopen "
                "the Session in DSH UI, then re-bind. " + _workspace_hint(project)
            )
            observed["workspace_state"] = "error"
        else:
            observed["last_error"] = (
                "Session workspace changed: "
                f"{current_workspace} != {binding['workspace']}. "
                + _workspace_hint(project)
            )
            observed["workspace_state"] = "mismatch"
        observed["expected_workspace"] = str(Path(binding["workspace"]).resolve())
        observed["actual_workspace"] = current_workspace
        observed["guidance"] = _workspace_hint(project)
        _state_dir(project, create=True)
        _write_json(_observer_path(project), observed)
        return observed
    try:
        stats = importer.decompress(session_dir, export_path)
        records = importer.extract(export_path)
        imported = importer.import_into(
            project, records, binding["session_id"], replace=True,
        )
        observed["messages"] = int(imported.get("messages") or 0)
        observed["decode"] = stats
        observed["expected_workspace"] = str(Path(binding["workspace"]).resolve())
        observed["actual_workspace"] = current_workspace
        observed["workspace_state"] = "ok"
        _clear_error(project)
    except Exception as exc:  # noqa: BLE001 - observer reports, never crashes the panel
        observed["last_error"] = f"{type(exc).__name__}: {str(exc)[:500]}"
    finally:
        try:
            export_path.unlink()
        except OSError:
            pass
    _state_dir(project, create=True)
    _write_json(_observer_path(project), observed)
    return observed


def watch(project, interval: int = 20) -> None:
    """Observe the bound Session without ever writing to DSH."""
    binding = load(project)
    session_dir = Path(binding["session_dir"])
    print(f"[observe] session={binding['session_id']} mode=observer")
    print(f"[observe] watching {session_dir}")
    last: dict | None = None
    while True:
        try:
            current = _fingerprint(session_dir)
            if current != last:
                result = observe_once(project)
                print(f"[observe] messages={result['messages']} "
                      f"error={result['last_error'] or '-'}")
                last = current
        except KeyboardInterrupt:
            print("\n[observe] stopped")
            return
        except Exception as exc:  # noqa: BLE001 - observer must keep running
            print(f"[observe] error: {type(exc).__name__}: {exc}")
        time.sleep(max(2, int(interval)))


def status_for_dir(project_dir: Path) -> dict:
    """Read-only status for the dashboard, without constructing a Project."""
    project = type("BindingProject", (), {
        "dir": Path(project_dir),
        "state_dir": Path(project_dir) / "state",
        "workspace": Path(project_dir) / "workspace",
    })()
    return status(project)


def suggest_correction(project) -> dict:
    """Build a correction proposal for the next DSH turn; never send it."""
    binding = load(project)
    current_workspace = _session_cwd(Path(binding["session_dir"]))
    if not current_workspace or not _same_dir(current_workspace, binding["workspace"]):
        message = (
            "Session workspace changed or cannot be verified; refusing to propose a correction. "
            + _workspace_hint(project)
        )
        record_error(project, message, actual=current_workspace or "")
        raise SessionBindingError(message)
    session_checks = _read_json(_state_dir(project) / "session-checks.json")
    state = _read_json(Path(project.dir) / "state" / "state.json")
    steps = state.get("steps") if isinstance(state.get("steps"), dict) else {}
    chosen = None
    if session_checks.get("failed"):
        chosen = (
            str(session_checks.get("step_id") or "s1"),
            {
                "id": session_checks.get("step_id") or "s1",
                "title": session_checks.get("step_title") or "",
                "status": "failed",
                "gaps": [f"{item.get('name')}: {item.get('detail')}"
                         for item in session_checks["failed"]],
                "last_attempt": {
                    "checks": session_checks["failed"],
                    "reason": "independent session checks failed",
                },
            },
        )
    for sid, step in steps.items():
        if chosen is not None:
            break
        if isinstance(step, dict) and step.get("status") in {"failed", "blocked", "unreviewed"}:
            chosen = (sid, step)
            break
    if chosen is None:
        result = {
            "version": 1,
            "mode": "observer",
            "read_only": True,
            "write_allowed": False,
            "available": False,
            "session_id": binding["session_id"],
            "reason": "no failed, blocked, or unreviewed step",
            "created_at": _now(),
        }
        _state_dir(project, create=True)
        _write_json(_state_dir(project) / "correction-suggestion.json", result)
        return result

    sid, step = chosen
    attempt = step.get("last_attempt") if isinstance(step.get("last_attempt"), dict) else {}
    checks = []
    for check in (attempt.get("checks") or step.get("checks") or []):
        if isinstance(check, dict) and not check.get("ok", True):
            checks.append({"name": check.get("name") or "check",
                           "detail": str(check.get("detail") or "")[:1000]})
    gaps = [str(gap) for gap in (attempt.get("gaps") or step.get("gaps") or []) if str(gap).strip()]
    reason = str(attempt.get("reason") or step.get("reason") or step.get("blocked_reason") or "")
    lines = [
        f"Please fix step {sid} ({step.get('title') or sid}) in the workspace.",
        "Do not edit the acceptance files or the test harness.",
        "The independent checks failed with these gaps:",
    ]
    if gaps:
        lines.extend(f"- {gap}" for gap in gaps)
    else:
        lines.append("- The last attempt did not satisfy the step acceptance criteria.")
    if checks:
        lines.append("Failed checks:")
        lines.extend(f"- {item['name']}: {item['detail']}" for item in checks)
    if reason:
        lines.append(f"Reviewer reason: {reason}")
    lines.append("After fixing, report the changed files and the exact test command/result.")
    message = "\n".join(lines)
    result = {
        "version": 1,
        "mode": "observer",
        "read_only": True,
        "write_allowed": False,
        "available": True,
        "session_id": binding["session_id"],
        "step_id": sid,
        "step_title": step.get("title") or "",
        "status": step.get("status") or "",
        "gaps": gaps,
        "failed_checks": checks,
        "reason": reason,
        "message": message,
        "created_at": _now(),
    }
    _state_dir(project, create=True)
    _write_json(_state_dir(project) / "correction-suggestion.json", result)
    md = _state_dir(project) / "correction-suggestion.md"
    md.write_text(
        f"# Correction proposal for {sid}\n\n"
        f"> Observer mode: Supervisor has not sent this message. Copy/send it in the DSH UI.\n\n"
        f"```text\n{message}\n```\n",
        encoding="utf-8",
    )
    return result


def correction_suggestion_for_dir(project_dir: Path) -> dict:
    return _read_json(Path(project_dir) / "state" / "correction-suggestion.json")


def check_bound_session(project, step_id: str = "") -> dict:
    """Run the plan's independent checks against the bound DSH workspace."""
    binding = load(project)
    observed = _read_json(_observer_path(project))
    if observed.get("last_error"):
        message = (
            "Session transcript observation failed; refusing to run checks until "
            "observe succeeds again: " + str(observed.get("last_error") or "")[:500]
        )
        record_error(project, message)
        raise SessionBindingError(message)
    current_workspace = _session_cwd(Path(binding["session_dir"]))
    if not current_workspace or not _same_dir(current_workspace, binding["workspace"]):
        message = (
            "Session workspace changed or cannot be verified; refusing to run checks. "
            + _workspace_hint(project)
        )
        record_error(project, message, actual=current_workspace or "")
        raise SessionBindingError(message)
    _, steps = load_plan(project)
    step = next((item for item in steps if item.id == step_id), None) if step_id else (steps[0] if steps else None)
    if step is None:
        raise SessionBindingError("no plan step to check")
    workspace = Path(binding["workspace"])
    values = {
        "{PY}": sys.executable,
        "{SCRIPTS}": str(Path(project.dir) / "scripts"),
    }
    checks = evidence.run_checks(
        workspace, step, values,
        allow_children=evidence.allow_check_children(project),
    )
    result = {
        "version": 1,
        "mode": "observer",
        "read_only": True,
        "write_allowed": False,
        "session_id": binding["session_id"],
        "step_id": step.id,
        "step_title": step.title,
        "workspace": str(workspace),
        "checks": checks,
        "failed": [item for item in checks if not item.get("ok")],
        "checked_at": _now(),
    }
    _state_dir(project, create=True)
    _write_json(_state_dir(project) / "session-checks.json", result)
    _clear_error(project)
    return result

