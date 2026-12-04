"""OS-level sandbox for planner-generated `command` checks.

A denylist is only a guardrail. This wraps every check in a Windows Job Object
that (a) is killed on close so a timeout can never leak a process tree, and
(b) caps the number of live processes so a check cannot spawn its own children
(the shell itself counts as one, so the limit is 2). On non-Windows it falls back
to a plain timeout-bounded run.

Honest boundary: this is process isolation, not filesystem/network isolation. A
check still runs as the current user and can read/write files it is entitled to.
A truly airtight sandbox needs a container or a VM.
"""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
from ctypes import wintypes
from types import SimpleNamespace

_JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
_JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION = 0x400
_JOB_OBJECT_LIMIT_ACTIVE_PROCESS = 0x8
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
    out = dict(os.environ if env is None else env)
    out.setdefault("PYTHONIOENCODING", "utf-8")
    return out


def run(command: str, cwd, timeout: float = 300, env=None):
    """Run `command` sandboxed; returns an object with .returncode/.stdout/.stderr."""
    if os.name != "nt":
        try:
            done = subprocess.run(
                command, cwd=str(cwd), shell=True, capture_output=True,
                text=True, encoding="utf-8", errors="replace",
                timeout=timeout, env=_env(env),
            )
        except subprocess.TimeoutExpired:
            return SimpleNamespace(returncode=-1, stdout="", stderr=f"[timeout after {timeout:.0f}s]")
        return done

    kernel32 = ctypes.windll.kernel32
    job = kernel32.CreateJobObjectW(None, None)
    if not job:
        return _fallback(command, cwd, timeout, env)

    info = _JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
    info.BasicLimitInformation.LimitFlags = (
        _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        | _JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION
        | _JOB_OBJECT_LIMIT_ACTIVE_PROCESS
    )
    # The shell is one process; allow it plus exactly one command process, but
    # nothing beyond that (a check cannot spawn its own children).
    info.BasicLimitInformation.ActiveProcessLimit = 2
    kernel32.SetInformationJobObject(
        job, _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION, ctypes.byref(info), ctypes.sizeof(info)
    )

    try:
        proc = subprocess.Popen(
            command, cwd=str(cwd), shell=True, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
            env=_env(env),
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


def _fallback(command: str, cwd, timeout: float, env) -> SimpleNamespace:
    try:
        done = subprocess.run(
            command, cwd=str(cwd), shell=True, capture_output=True,
            text=True, encoding="utf-8", errors="replace", timeout=timeout, env=_env(env),
        )
    except subprocess.TimeoutExpired:
        return SimpleNamespace(returncode=-1, stdout="", stderr=f"[timeout after {timeout:.0f}s]")
    return done


def supported() -> bool:
    return os.name == "nt"


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    r = run('python -c "print(123)"', cwd=".", timeout=30)
    print("basic:", r.returncode, repr(r.stdout.strip()))
    r2 = run('python -c "import subprocess,sys; subprocess.run([sys.executable,\'-c\',\'print(1)\'])"', cwd=".", timeout=30)
    print("spawn-child:", r2.returncode, repr(r2.stderr.strip()[-160:]))
