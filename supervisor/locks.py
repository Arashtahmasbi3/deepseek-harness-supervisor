"""Cross-process, per-project lock with lease + heartbeat.

Why a directory lock instead of an in-memory lock: `run`, `loop`, and `watch`
are separate processes (and the same project can be touched by a manual CLI
while the watcher is alive). An RLock in one process cannot see them.

The lock is a directory next to the project:

    projects/<name>/.supervisor-lock/
        meta.json       # owner pid, process start time, run id, mode, heartbeat

Acquisition is `os.mkdir` (atomic on Windows and POSIX). A stale lock is only
taken over after proving the recorded owner process is really gone: PID reuse
is detected with the process start time. A live owner with a stale heartbeat is
never evicted (the process may be suspended or paused).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import socket
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

try:  # psutil is already a runtime dependency for telemetry; optional here.
    import psutil as _psutil
except ImportError:  # pragma: no cover - minimal installs
    _psutil = None

LOCK_NAME = ".supervisor-lock"
META_NAME = "meta.json"
DEFAULT_LEASE_S = 90.0
DEFAULT_HEARTBEAT_S = 15.0


class ProjectBusy(RuntimeError):
    """Raised when another live process owns the project lock."""

    def __init__(self, project: str, holder: dict | None, reason: str = ""):
        self.project = project
        self.holder = holder or {}
        self.reason = reason or "another supervisor process owns this project"
        super().__init__(f"{project}: {self.reason}")


def _safe_name(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", str(name)) or "project"


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        # Windows PIDs can be reused quickly; os.kill(pid, 0) and some psutil
        # states can still report a reaped PID as existing. Check the kernel
        # process object and its exit code instead.
        try:
            import ctypes
            from ctypes import wintypes
            kernel32 = ctypes.windll.kernel32
            handle = kernel32.OpenProcess(0x00100000, False, int(pid))  # SYNCHRONIZE
            if not handle:
                return False
            try:
                wait = kernel32.WaitForSingleObject(handle, 0)
                if wait == 0x00000102:  # WAIT_TIMEOUT
                    return True
                code = wintypes.DWORD()
                if kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                    return code.value == 259  # STILL_ACTIVE
                return False
            finally:
                kernel32.CloseHandle(handle)
        except Exception:  # noqa: BLE001
            pass
    if _psutil is not None:
        try:
            return bool(_psutil.pid_exists(pid))
        except Exception:  # noqa: BLE001
            return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _process_start_time(pid: int) -> float:
    """Best-effort process creation time in Unix seconds (0.0 when unknown)."""
    if pid <= 0:
        return 0.0
    if _psutil is not None:
        try:
            return float(_psutil.Process(pid).create_time())
        except Exception:  # noqa: BLE001
            return 0.0
    if os.name == "nt":  # pragma: no cover - exercised on Windows without psutil
        try:
            import ctypes
            from ctypes import wintypes

            kernel32 = ctypes.windll.kernel32
            handle = kernel32.OpenProcess(0x1000, False, pid)  # QUERY_LIMITED_INFORMATION
            if not handle:
                return 0.0
            creation = wintypes.FILETIME()
            exit_time = wintypes.FILETIME()
            kernel = wintypes.FILETIME()
            user = wintypes.FILETIME()
            ok = kernel32.GetProcessTimes(
                handle, ctypes.byref(creation), ctypes.byref(exit_time),
                ctypes.byref(kernel), ctypes.byref(user),
            )
            kernel32.CloseHandle(handle)
            if not ok:
                return 0.0
            ticks = (creation.dwHighDateTime << 32) + creation.dwLowDateTime
            return (ticks - 116444736000000000) / 10_000_000.0
        except Exception:  # noqa: BLE001
            return 0.0
    try:
        fields = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8").split()
        ticks = float(fields[21])
        btime = 0.0
        for line in Path("/proc/stat").read_text(encoding="utf-8").splitlines():
            if line.startswith("btime "):
                btime = float(line.split()[1])
                break
        return btime + ticks / os.sysconf("SC_CLK_TCK")
    except Exception:  # noqa: BLE001
        return 0.0


def _same_process(meta: dict) -> bool:
    """True only when the recorded PID still belongs to the recorded process."""
    pid = int(meta.get("owner_pid") or 0)
    if not _pid_alive(pid):
        return False
    recorded = float(meta.get("process_start") or 0.0)
    actual = _process_start_time(pid)
    if recorded <= 0 or actual <= 0:
        # Unknown start time: do not evict a live PID. Conservative is safer.
        return True
    return abs(recorded - actual) <= 1.5


def _now() -> float:
    return time.time()


def _iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


@dataclass
class LockHandle:
    manager: "ProjectLockManager"
    project: str
    path: Path
    meta: dict
    _stop: threading.Event
    _thread: threading.Thread | None = None

    @property
    def run_id(self) -> str:
        return str(self.meta.get("run_id") or "")

    def renew(self) -> bool:
        self.meta["heartbeat_at"] = _now()
        self.meta["lease_until"] = self.meta["heartbeat_at"] + float(self.meta["lease_s"])
        return self.manager._write_meta(self.path, self.meta)

    def release(self) -> bool:
        return self.manager.release(self)


class ProjectLockManager:
    def __init__(
        self,
        root: Path | None = None,
        lease_s: float = DEFAULT_LEASE_S,
        heartbeat_s: float = DEFAULT_HEARTBEAT_S,
        events_path: Path | None = None,
    ):
        self.root = Path(root) if root else Path(__file__).resolve().parents[1]
        self.lease_s = max(2.0, float(lease_s))
        self.heartbeat_s = max(0.5, min(float(heartbeat_s), self.lease_s / 2))
        self.events_path = Path(events_path) if events_path else self.root / "logs" / "project-locks.jsonl"
        self._event_lock = threading.Lock()
        self._handles: dict[str, LockHandle] = {}

    # ---------- paths ----------
    def lock_path(self, project) -> Path:
        directory = Path(getattr(project, "dir", project))
        return directory / LOCK_NAME

    def _meta_path(self, lock_dir: Path) -> Path:
        return lock_dir / META_NAME

    # ---------- public ----------
    def acquire(self, project, mode: str = "run", run_id: str = "", lease_s: float | None = None) -> LockHandle:
        project_name = str(getattr(project, "name", Path(str(project)).name))
        lock_dir = self.lock_path(project)
        lock_dir.parent.mkdir(parents=True, exist_ok=True)
        run_id = run_id or uuid.uuid4().hex
        lease = max(2.0, float(lease_s or self.lease_s))

        existing = self._read_meta(lock_dir)
        if existing:
            holder = self.describe(existing)
            if holder["alive"]:
                self._event("lock_rejected", project_name, run_id=run_id, mode=mode,
                            owner_pid=holder.get("owner_pid"), reason="owner_alive")
                raise ProjectBusy(project_name, holder, "owner process is still alive")
            # Owner is gone: prove it, then move the stale directory aside.
            stale = lock_dir.with_name(f"{LOCK_NAME}.stale-{uuid.uuid4().hex}")
            try:
                os.rename(lock_dir, stale)
            except OSError:
                # Someone else won the takeover race; report the new holder.
                current = self._read_meta(lock_dir)
                raise ProjectBusy(project_name, self.describe(current) if current else None,
                                  "stale lock takeover lost a race")
            self._event("lock_stale_recovered", project_name, run_id=run_id, mode=mode,
                        owner_pid=existing.get("owner_pid"))
            self._rmtree(stale)

        for _ in range(3):
            try:
                os.mkdir(lock_dir)
            except FileExistsError:
                current = self._read_meta(lock_dir)
                if current and self.describe(current)["alive"]:
                    self._event("lock_rejected", project_name, run_id=run_id, mode=mode,
                                owner_pid=current.get("owner_pid"), reason="race")
                    raise ProjectBusy(project_name, self.describe(current), "lock acquired by another process")
                # Directory exists without readable metadata: only reclaim when
                # it is clearly old, otherwise treat it as initializing.
                try:
                    age = _now() - lock_dir.stat().st_mtime
                except OSError:
                    age = 0.0
                if age > max(5.0, lease):
                    stale_path = lock_dir.with_name(f"{LOCK_NAME}.stale-{uuid.uuid4().hex}")
                    try:
                        os.rename(lock_dir, stale_path)
                    except OSError:
                        pass
                    else:
                        self._rmtree(stale_path)
                continue
            except OSError as exc:
                raise ProjectBusy(project_name, None, f"cannot create lock: {exc}") from exc

            started = _now()
            meta = {
                "project": project_name,
                "owner_pid": os.getpid(),
                "process_start": _process_start_time(os.getpid()),
                "run_id": run_id,
                "mode": mode,
                "host": socket.gethostname(),
                "acquired_at": _iso(),
                "acquired_epoch": started,
                "heartbeat_at": started,
                "lease_s": lease,
                "lease_until": started + lease,
            }
            if not self._write_meta(lock_dir, meta):
                self._rmtree(lock_dir)
                raise ProjectBusy(project_name, None, "could not write lock metadata")
            handle = LockHandle(self, project_name, lock_dir, meta,
                                threading.Event())
            handle._thread = threading.Thread(
                target=self._heartbeat_loop, args=(handle,), name=f"lock-heartbeat-{project_name}",
                daemon=True,
            )
            handle._thread.start()
            self._handles[project_name] = handle
            self._event("lock_acquired", project_name, run_id=run_id, mode=mode,
                        owner_pid=meta["owner_pid"], lease_s=lease)
            return handle

        raise ProjectBusy(project_name, None, "could not acquire lock after retries")

    def release(self, handle: LockHandle) -> bool:
        if handle._stop.is_set():
            return False
        handle._stop.set()
        thread = handle._thread
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=1.0)

        current = self._read_meta(handle.path)
        if not current:
            self._handles.pop(handle.project, None)
            return False
        if int(current.get("owner_pid") or 0) != os.getpid() or current.get("run_id") != handle.run_id:
            # Never delete a lock we no longer own (e.g. after a stale takeover).
            self._event("lock_release_denied", handle.project, run_id=handle.run_id,
                        owner_pid=current.get("owner_pid"), reason="not_owner")
            self._handles.pop(handle.project, None)
            return False
        try:
            self._meta_path(handle.path).unlink()
            os.rmdir(handle.path)
        except OSError:
            # If a foreign file appeared, keep the directory but log.
            self._event("lock_release_failed", handle.project, run_id=handle.run_id,
                        owner_pid=os.getpid())
            self._handles.pop(handle.project, None)
            return False
        self._handles.pop(handle.project, None)
        self._event("lock_released", handle.project, run_id=handle.run_id, owner_pid=os.getpid())
        return True

    def holder(self, project) -> dict | None:
        meta = self._read_meta(self.lock_path(project))
        return self.describe(meta) if meta else None

    def is_locked(self, project) -> bool:
        holder = self.holder(project)
        return bool(holder and holder["alive"])

    def describe(self, meta: dict | None) -> dict:
        if not meta:
            return {"alive": False, "fresh": False, "stale": True}
        out = dict(meta)
        out["alive"] = _same_process(meta)
        heartbeat = float(meta.get("heartbeat_at") or 0.0)
        lease = float(meta.get("lease_s") or self.lease_s)
        out["fresh"] = bool(out["alive"] and heartbeat and (_now() - heartbeat) <= lease)
        out["stale"] = not out["alive"]
        out["age_s"] = round(_now() - float(meta.get("acquired_at_epoch") or 0.0), 1)
        out["heartbeat_age_s"] = round(_now() - heartbeat, 1) if heartbeat else None
        return out

    # ---------- internals ----------
    def _heartbeat_loop(self, handle: LockHandle) -> None:
        while not handle._stop.wait(self.heartbeat_s):
            handle.meta["heartbeat_at"] = _now()
            handle.meta["lease_until"] = handle.meta["heartbeat_at"] + float(handle.meta["lease_s"])
            if not self._write_meta(handle.path, handle.meta):
                return

    def _read_meta(self, lock_dir: Path) -> dict | None:
        if not lock_dir.is_dir():
            return None
        path = self._meta_path(lock_dir)
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return value if isinstance(value, dict) else None

    def _write_meta(self, lock_dir: Path, meta: dict) -> bool:
        if not lock_dir.is_dir():
            return False
        tmp = lock_dir / "meta.tmp"
        try:
            tmp.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, self._meta_path(lock_dir))
            return True
        except OSError:
            return False

    def _rmtree(self, path: Path) -> None:
        import shutil

        try:
            shutil.rmtree(path, ignore_errors=True)
        except OSError:
            pass

    def _event(self, kind: str, project: str, **fields) -> None:
        entry = {"ts": _iso(), "event": kind, "project": project}
        entry.update({key: value for key, value in fields.items() if value is not None})
        try:
            self.events_path.parent.mkdir(parents=True, exist_ok=True)
            with self._event_lock:
                with self.events_path.open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except OSError:
            pass


def lock_key(project) -> str:
    """Stable short key for logs/UI (not used for the lock path itself)."""
    name = str(getattr(project, "name", project))
    return hashlib.sha256(name.encode("utf-8")).hexdigest()[:12]
