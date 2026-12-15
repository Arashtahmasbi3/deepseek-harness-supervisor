"""OS-level sandbox for planner-generated `command` checks.

Layers:
1. Windows Job Object (default): killed on close (a timeout can never leak a
   process tree) and capped at 2 live processes (the shell + one command, so a
   check cannot spawn its own children).
2. Network: every proxy variable is pointed at a dead local port, so HTTP(S)
   clients that honour proxies cannot reach the network.
3. Optional Docker backend (`SUPERVISOR_SANDBOX=docker`): `--network none
   --read-only` with only the workspace mounted — full filesystem/network
   isolation. Needs Docker installed and only works for commands that do not
   reference the host Python (`{PY}`).

Honest boundary: without Docker, this is process isolation + a proxy block, not
full filesystem/network isolation. A check still runs as the current user and can
read/write files it is entitled to. A truly airtight sandbox needs a container
or a VM, which is exactly what the `docker` backend provides when available.
"""

from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import sys
from ctypes import wintypes
from types import SimpleNamespace

_JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
_JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION = 0x400
_JOB_OBJECT_LIMIT_ACTIVE_PROCESS = 0x8
# Default keeps the check sandbox to one process. A project that explicitly
# opts in (quality.allow_check_children) gets a bounded child-process budget.
_DEFAULT_ACTIVE_PROCESS_LIMIT = 1
_CHECK_CHILD_PROCESS_LIMIT = 64
_JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9

_PROCESS_SET_QUOTA = 0x0100
_PROCESS_TERMINATE = 0x0001
_PROCESS_SET_INFORMATION = 0x0200


class _JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_longlong),
        ("PerJobUserTimeLimit", ctypes.c_longlong),
        ("LimitFlags", wintypes.DWORD),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", wintypes.DWORD),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", wintypes.DWORD),
        ("SchedulingClass", wintypes.DWORD),
    ]


class _IO_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("ReadOperationCount", ctypes.c_ulonglong),
        ("WriteOperationCount", ctypes.c_ulonglong),
        ("OtherOperationCount", ctypes.c_ulonglong),
        ("ReadTransferCount", ctypes.c_ulonglong),
        ("WriteTransferCount", ctypes.c_ulonglong),
        ("OtherTransferCount", ctypes.c_ulonglong),
    ]


class _JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", _JOBOBJECT_BASIC_LIMIT_INFORMATION),
        ("IoInfo", _IO_COUNTERS),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


def _env(env=None) -> dict:
    try:
        from .security import scrub_env
        out = scrub_env(env)
    except Exception:  # noqa: BLE001
        out = dict(os.environ if env is None else env)
    out.setdefault("PYTHONIOENCODING", "utf-8")
    out.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    return out


def _dead_proxy_env(env=None) -> dict:
    """Point every proxy variable at a dead local port so HTTP(S) clients that
    honour proxies cannot reach the network. Raw sockets and DNS are not covered.
    """
    out = _env(env)
    dead = "http://127.0.0.1:9/"
    for key in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        out[key] = dead
    out["NO_PROXY"] = ""
    out["no_proxy"] = ""
    return out


def run(command: str, cwd, timeout: float = 300, env=None, memory_mb: int = 0,
        cpu_s: float = 0, allow_children: bool = False):
    """Run `command` sandboxed; returns an object with .returncode/.stdout/.stderr.

    The executable is checked against the allowlist before any process starts.
    The denylist in `evidence.py` remains a secondary guard, not the primary
    control. Backend is chosen by `SUPERVISOR_SANDBOX` (default `job`).
    """
    try:
        from .security import CommandDenied, validate_command
        argv = validate_command(command, allow_shell=False)
    except CommandDenied as exc:
        return SimpleNamespace(returncode=-126, stdout="", stderr=f"[security] {exc}")
    memory_mb = int(memory_mb or os.environ.get("SUPERVISOR_SANDBOX_MEMORY_MB") or 2048)
    cpu_s = float(cpu_s or os.environ.get("SUPERVISOR_SANDBOX_CPU_S") or timeout)
    backend = (os.environ.get("SUPERVISOR_SANDBOX") or "job").lower()
    if backend == "docker":
        return _run_docker(argv, cwd, timeout, env, allow_children=allow_children)
    return _run_job(argv, cwd, timeout, env, memory_mb=memory_mb, cpu_s=cpu_s,
                    allow_children=allow_children)


def _run_docker(argv, cwd, timeout: float, env=None, allow_children: bool = False):
    if isinstance(argv, str):
        argv = [argv]
    docker = shutil.which("docker")
    if not docker:
        if os.environ.get("SUPERVISOR_SANDBOX_ALLOW_FALLBACK") == "1":
            result = _run_job(argv, cwd, timeout, env, allow_children=allow_children)
            result.stderr = (result.stderr or "") + "\n[sandbox] docker not found; explicit fallback to job object"
            return result
        return SimpleNamespace(
            returncode=-127, stdout="",
            stderr="[sandbox] docker backend requested but docker is unavailable; refusing to weaken isolation",
        )
    image = os.environ.get("SUPERVISOR_SANDBOX_IMAGE") or "python:3.11-alpine"
    import shlex as _shlex
    argv = [
        docker, "run", "--rm", "--network", "none", "--read-only",
        "-v", f"{cwd}:/ws", "-w", "/ws", image, "sh", "-c", _shlex.join(argv),
    ]
    try:
        proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, encoding="utf-8", errors="replace")
        out, err = proc.communicate(timeout=timeout)
        return SimpleNamespace(returncode=proc.returncode, stdout=out or "", stderr=err or "")
    except subprocess.TimeoutExpired:
        proc.kill()
        out, err = proc.communicate()
        return SimpleNamespace(returncode=-1, stdout=out or "", stderr=(err or "") + f"\n[timeout after {timeout:.0f}s]")
    except OSError as exc:
        return SimpleNamespace(returncode=-1, stdout="", stderr=f"docker run failed: {exc}")


def _run_job(argv, cwd, timeout: float, env=None, memory_mb: int = 0, cpu_s: float = 0,
             allow_children: bool = False):
    if os.name != "nt":
        try:
            done = subprocess.run(
                argv, cwd=str(cwd), shell=False, capture_output=True,
                text=True, encoding="utf-8", errors="replace",
                timeout=timeout, env=_dead_proxy_env(env),
            )
        except subprocess.TimeoutExpired:
            return SimpleNamespace(returncode=-1, stdout="", stderr=f"[timeout after {timeout:.0f}s]")
        return done

    kernel32 = ctypes.windll.kernel32
    job = kernel32.CreateJobObjectW(None, None)
    if not job:
        return _fallback(argv, cwd, timeout, env)

    info = _JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
    info.BasicLimitInformation.LimitFlags = (
        _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        | _JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION
        | _JOB_OBJECT_LIMIT_ACTIVE_PROCESS
    )
    info.BasicLimitInformation.ActiveProcessLimit = (
        _CHECK_CHILD_PROCESS_LIMIT if allow_children
        else _DEFAULT_ACTIVE_PROCESS_LIMIT
    )
    if allow_children:
        info.BasicLimitInformation.LimitFlags |= _JOB_OBJECT_LIMIT_ACTIVE_PROCESS
    if memory_mb and int(memory_mb) > 0:
        info.ProcessMemoryLimit = int(memory_mb) * 1024 * 1024
        info.JobMemoryLimit = int(memory_mb) * 1024 * 1024
        info.BasicLimitInformation.LimitFlags |= 0x00000100 | 0x00000200  # process/job memory
    if cpu_s and float(cpu_s) > 0:
        info.BasicLimitInformation.PerProcessUserTimeLimit = int(float(cpu_s) * 10_000_000)
        info.BasicLimitInformation.LimitFlags |= 0x00000002  # job time
    kernel32.SetInformationJobObject(
        job, _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION, ctypes.byref(info), ctypes.sizeof(info)
    )

    try:
        proc = subprocess.Popen(
            argv, cwd=str(cwd), shell=False, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
            env=_dead_proxy_env(env),
        )
    except OSError as exc:
        kernel32.CloseHandle(job)
        return SimpleNamespace(returncode=-1, stdout="", stderr=str(exc))

    handle = kernel32.OpenProcess(
        _PROCESS_SET_QUOTA | _PROCESS_TERMINATE | _PROCESS_SET_INFORMATION, False, proc.pid
    )
    if handle:
        kernel32.AssignProcessToJobObject(job, handle)
        kernel32.CloseHandle(handle)

    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        kernel32.TerminateJobObject(job, 1)
        proc.kill()
        out, err = proc.communicate()
        kernel32.CloseHandle(job)
        return SimpleNamespace(returncode=-1, stdout=out or "", stderr=(err or "") + f"\n[timeout after {timeout:.0f}s]")
    kernel32.CloseHandle(job)
    return SimpleNamespace(returncode=proc.returncode, stdout=out or "", stderr=err or "")


def _fallback(argv, cwd, timeout: float, env) -> SimpleNamespace:
    try:
        done = subprocess.run(
            argv, cwd=str(cwd), shell=False, capture_output=True,
            text=True, encoding="utf-8", errors="replace", timeout=timeout, env=_dead_proxy_env(env),
        )
    except subprocess.TimeoutExpired:
        return SimpleNamespace(returncode=-1, stdout="", stderr=f"[timeout after {timeout:.0f}s]")
    return done


def supported() -> bool:
    return os.name == "nt" or shutil.which("docker") is not None


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    r = run('python -c "print(123)"', cwd=".", timeout=30)
    print("basic:", r.returncode, repr(r.stdout.strip()))
    r2 = run('python -c "import subprocess,sys; subprocess.run([sys.executable,\'-c\',\'print(1)\'])"', cwd=".", timeout=30)
    print("spawn-child:", r2.returncode, repr(r2.stderr.strip()[-160:]))
