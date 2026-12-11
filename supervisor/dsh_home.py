"""Per-project isolated DSH home and DSH Web UI process management.

The shared ``~/.dsh`` home let a DSH UI agent write outside the selected
workspace. A project-scoped home, started from the project workspace, confines
the DSH runtime. This module owns only the processes it starts (via
``ProcessRegistry``); an external DSH UI is never killed.

Credentials stay outside the repository: the isolated DSH home lives under
``%LOCALAPPDATA%/Supervisor/dsh-homes``. The project state stores only paths and
status, never credential contents.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .procs import ProcessRegistry
from .settings import ROOT

STATE_NAME = "dsh-home.json"
LOG_DIR = ROOT / "logs" / "dsh-ui"
MAX_WAIT_S = 12.0


class DshHomeError(RuntimeError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", str(name)) or "project"


def _localappdata() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        raise DshHomeError("LOCALAPPDATA is unavailable; Windows is required")
    return Path(base) / "Supervisor" / "dsh-homes"


def target_home(project, *, root: Path | None = None) -> Path:
    return Path(root) / _safe(project.name) if root else _localappdata() / _safe(project.name)


def _source_home(source_home: str | None) -> Path:
    value = Path(source_home or os.environ.get("DSH_HOME") or (Path.home() / ".dsh"))
    return value.expanduser().resolve()


def _state_path(project) -> Path:
    return Path(project.state_dir) / STATE_NAME


def _write_state(project, payload: dict) -> None:
    path = _state_path(project)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _read_state(project) -> dict:
    try:
        value = json.loads(_state_path(project).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _workspace_manifest(project) -> dict:
    workspace = Path(project.workspace).resolve()
    try:
        workspace.relative_to(Path(project.dir).resolve())
    except ValueError as exc:
        raise DshHomeError("project workspace is outside the project directory") from exc
    workspace.mkdir(parents=True, exist_ok=True)
    sid = str(uuid.uuid4())
    now = _now()
    return {
        "unit": {"name": "workspace", "version": 2},
        "global": {
            "initialized": True,
            "defaultWorkspaceId": sid,
            "workspaceIds": [sid],
            "archivedSessionIds": [],
            "pinnedSessionIds": [],
        },
        "tables": {
            "workspaces": {
                sid: {
                    "path": str(workspace),
                    "title": _safe(project.name),
                    "sessionIds": [],
                    "createdAt": now,
                    "updatedAt": now,
                }
            }
        },
    }


def provision(project, *, source_home: str | None = None, force: bool = False,
              root: Path | None = None) -> dict:
    """Create the isolated DSH home. Credentials are copied outside the repo."""
    source = _source_home(source_home)
    if not (source / "profiles").is_dir():
        raise DshHomeError(f"source DSH profiles not found: {source / 'profiles'}")
    home = target_home(project, root=root).resolve()
    if home == source:
        raise DshHomeError("source and isolated DSH home must differ")
    if home.is_dir() and not force:
        existing = _read_state(project)
        if existing.get("home") == str(home):
            return status(project, root=root)
    home.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source / "profiles", home / "profiles", dirs_exist_ok=True)
    credentials = source / ".credentials.yaml"
    if credentials.is_file():
        shutil.copy2(credentials, home / ".credentials.yaml")
    storages = home / "storages"
    storages.mkdir(parents=True, exist_ok=True)
    (storages / "workspace.json").write_text(
        json.dumps(_workspace_manifest(project), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    payload = {
        "version": 1,
        "project": project.name,
        "home": str(home),
        "workspace": str(Path(project.workspace).resolve()),
        "source_home": str(source),
        "credentials_present": credentials.is_file(),
        "created_at": _now(),
        "mode": "isolated",
    }
    _write_state(project, payload)
    return status(project, root=root)


def status(project, *, root: Path | None = None) -> dict:
    expected = target_home(project, root=root).resolve()
    state = _read_state(project)
    home = Path(state.get("home") or expected)
    manifest = home / "storages" / "workspace.json"
    return {
        "project": project.name,
        "home": str(home),
        "expected_home": str(expected),
        "isolated": home.resolve() != _source_home(None),
        "workspace": str(Path(project.workspace).resolve()),
        "credentials_present": (home / ".credentials.yaml").is_file(),
        "workspace_manifest": manifest.is_file(),
        "state": state,
    }


def _dsh_executable() -> str:
    from .executor import resolve_dsh
    exe = resolve_dsh({})
    if not exe:
        raise DshHomeError("dsh executable not found")
    return exe


def _log_path(project) -> Path:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    return LOG_DIR / f"{_safe(project.name)}-{stamp}-{uuid.uuid4().hex[:6]}.log"


def start(project, *, port: int = 8795, source_home: str | None = None,
          registry_path: Path | None = None) -> dict:
    """Start one project-owned DSH UI; never touch an external DSH process."""
    current = provision(project, source_home=source_home)
    home = Path(current["home"])
    registry = ProcessRegistry(path=registry_path) if registry_path else ProcessRegistry()
    name = f"dsh-ui:{project.name}"
    owned = registry.owned(name)
    if owned:
        return {**current, "started": False, "pid": owned.get("pid"), "reason": "already owned"}
    exe = _dsh_executable()
    log_path = _log_path(project)
    log = log_path.open("a", encoding="utf-8")
    env = dict(os.environ)
    env["DSH_HOME"] = str(home)
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    try:
        proc = subprocess.Popen(
            [exe, "web", "--host", "127.0.0.1", "--port", str(port), "--no-open"],
            cwd=str(Path(project.workspace)),
            env=env, stdout=log, stderr=subprocess.STDOUT,
            creationflags=flags,
        )
    except OSError as exc:
        log.close()
        raise DshHomeError(f"could not start DSH UI: {exc}") from exc
    registry.register(name, proc, kind="dsh-ui", parent_run_id=registry.run_id)
    url = ""
    deadline = time.time() + MAX_WAIT_S
    while time.time() < deadline:
        if proc.poll() is not None:
            break
        try:
            text = log_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
        match = re.search(r"dsh web:\s+(http://\S+)", text)
        if match:
            url = match.group(1)
            break
        time.sleep(0.25)
    # The launch URL carries a local access token. Keep it out of persistent
    # logs/evidence; print it only to the operator when requested.
    try:
        log.flush()
        raw_log = log_path.read_text(encoding="utf-8", errors="replace")
        safe_log = re.sub(r"token=[^&\s]+", "token=<redacted>", raw_log)
        if safe_log != raw_log:
            log.seek(0)
            log.truncate()
            log.write(safe_log)
            log.flush()
    except OSError:
        pass
    log.close()
    state = {
        "version": 1,
        "project": project.name,
        "home": str(home),
        "workspace": str(Path(project.workspace).resolve()),
        "pid": proc.pid,
        "port": int(port),
        "started_at": _now(),
        "log": str(log_path),
    }
    _write_state(project, {**current.get("state", {}), "running": state})
    return {**current, "started": True, "pid": proc.pid, "url": url,
            "log": str(log_path), "workspace_manifest": True}


def stop(project, *, registry_path: Path | None = None) -> dict:
    registry = ProcessRegistry(path=registry_path) if registry_path else ProcessRegistry()
    name = f"dsh-ui:{project.name}"
    stopped = registry.terminate(name)
    state = _read_state(project)
    running = state.pop("running", None)
    _write_state(project, state)
    return {"project": project.name, "stopped": bool(stopped), "pid": (running or {}).get("pid")}
