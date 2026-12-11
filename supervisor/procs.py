"""Registry of processes that the supervisor itself started.

The old `boot` killed every `DeepSeek Harness.exe` / `dsh.exe` on the machine.
That is unsafe: it can kill the user's active host or another independent
project. This registry records PID + process start time + run id for only the
processes we spawn; before terminating anything we prove that the PID still
belongs to that exact process (start time match). Unowned processes are never
touched.
"""

from __future__ import annotations

import json
import os
import threading
import time
import uuid
from pathlib import Path

try:
    import psutil as _psutil
except ImportError:  # pragma: no cover
    _psutil = None

from .locks import _pid_alive, _process_start_time

DEFAULT_PATH = Path(__file__).resolve().parents[1] / "logs" / "processes.json"


def _terminate_windows_pid(pid: int) -> None:
    import ctypes
    process_terminate = 0x0001
    handle = ctypes.windll.kernel32.OpenProcess(process_terminate, False, int(pid))
    if handle:
        try:
            ctypes.windll.kernel32.TerminateProcess(handle, 1)
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)


class ProcessRegistry:
    def __init__(self, path: Path | None = None, run_id: str = ""):
        self.path = Path(path) if path else DEFAULT_PATH
        self.run_id = run_id or uuid.uuid4().hex
        self.lock = threading.RLock()
        self.data = self._load()

    # ---------- persistence ----------
    def _load(self) -> dict:
        try:
            value = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"run_id": self.run_id, "processes": {}}
        if not isinstance(value, dict) or not isinstance(value.get("processes"), dict):
            return {"run_id": self.run_id, "processes": {}}
        return value

    def _save(self) -> None:
        with self.lock:
            self.data["run_id"] = self.run_id
            self.data["updated_at"] = time.time()
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, self.path)

    # ---------- ownership ----------
    def register(self, name: str, proc, *, parent_pid: int | None = None,
                 kind: str = "service", parent_run_id: str = "") -> dict:
        pid = int(getattr(proc, "pid", 0) or 0)
        entry = {
            "name": name,
            "pid": pid,
            "start_time": _process_start_time(pid),
            "run_id": self.run_id,
            "parent_run_id": parent_run_id or self.run_id,
            "parent_pid": parent_pid or os.getpid(),
            "kind": kind,
            "registered_at": time.time(),
            "command": " ".join(str(a) for a in (getattr(proc, "args", []) or []))[:500],
        }
        with self.lock:
            self.data.setdefault("processes", {})[name] = entry
            self._save()
        return entry

    def unregister(self, name: str, pid: int | None = None) -> None:
        with self.lock:
            current = self.data.get("processes", {}).get(name)
            if not current:
                return
            if pid is not None and int(current.get("pid") or 0) != int(pid):
                return
            self.data["processes"].pop(name, None)
            self._save()

    def owned(self, name: str) -> dict | None:
        with self.lock:
            entry = self.data.get("processes", {}).get(name)
            if not isinstance(entry, dict):
                return None
            pid = int(entry.get("pid") or 0)
            if not _pid_alive(pid):
                return None
            recorded = float(entry.get("start_time") or 0.0)
            actual = _process_start_time(pid)
            if recorded <= 0 or actual <= 0:
                # Without a verifiable start time we cannot prove ownership.
                return None
            if abs(recorded - actual) > 1.5:
                return None
            return dict(entry)

    def is_owned(self, name: str) -> bool:
        return self.owned(name) is not None

    def owned_entries(self) -> dict[str, dict]:
        return {
            name: entry
            for name in list(self.data.get("processes", {}))
            if (entry := self.owned(name)) is not None
        }

    def prune_stale(self) -> list[str]:
        removed: list[str] = []
        with self.lock:
            for name in list(self.data.get("processes", {})):
                if self.owned(name) is None:
                    self.data["processes"].pop(name, None)
                    removed.append(name)
            if removed:
                self._save()
        return removed

    # ---------- termination ----------
    def terminate(self, name: str, timeout: float = 5.0) -> bool:
        entry = self.owned(name)
        if not entry:
            return False
        pid = int(entry["pid"])
        if _psutil is not None:
            try:
                proc = _psutil.Process(pid)
                children = proc.children(recursive=True)
                for child in children:
                    try:
                        child.terminate()
                    except Exception:  # noqa: BLE001
                        pass
                proc.terminate()
                gone, alive = _psutil.wait_procs([proc, *children], timeout=timeout)
                for item in alive:
                    try:
                        item.kill()
                    except Exception:  # noqa: BLE001
                        pass
                self.unregister(name, pid)
                return True
            except Exception:  # noqa: BLE001
                pass
        try:
            if os.name == "nt":
                _terminate_windows_pid(pid)
            else:
                os.kill(pid, 9)
        except OSError:
            pass
        self.unregister(name, pid)
        return True

    def terminate_all_owned(self, timeout: float = 5.0) -> list[str]:
        stopped = []
        for name in list(self.data.get("processes", {})):
            if self.terminate(name, timeout=timeout):
                stopped.append(name)
        return stopped

    def leftovers(self) -> dict[str, dict]:
        """Owned processes from previous runs that are still alive."""
        return {
            name: entry
            for name, entry in self.owned_entries().items()
            if entry.get("run_id") != self.run_id
        }
