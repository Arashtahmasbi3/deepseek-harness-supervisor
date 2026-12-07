"""Small, dependency-light system metrics for the live panel.

Global CPU/RAM use Win32 calls (ctypes) so they always work; process CPU/RSS
use psutil when available and degrade to zero otherwise. GPU data comes from
nvidia-smi. Everything is sampled on demand and cached by the telemetry layer.
"""

from __future__ import annotations

import ctypes
import os
import subprocess
import threading

try:  # optional but recommended; see requirements.txt
    import psutil as _psutil
except ImportError:  # pragma: no cover - exercised only on minimal installs
    _psutil = None

_lock = threading.Lock()
_prev_cpu: tuple[int, int, int] | None = None


if os.name == "nt":
    class _FILETIME(ctypes.Structure):
        _fields_ = [
            ("dwLowDateTime", ctypes.c_ulong),
            ("dwHighDateTime", ctypes.c_ulong),
        ]

    class _MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [
            ("dwLength", ctypes.c_ulong),
            ("dwMemoryLoad", ctypes.c_ulong),
            ("ullTotalPhys", ctypes.c_ulonglong),
            ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong),
            ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong),
            ("ullAvailVirtual", ctypes.c_ulonglong),
            ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]

    _kernel32 = ctypes.windll.kernel32


def _ft(value) -> int:
    return (value.dwHighDateTime << 32) + value.dwLowDateTime


def cpu_percent() -> float:
    """Global CPU usage in percent (0..100), Win32 delta or psutil."""
    global _prev_cpu
    if os.name != "nt":
        if _psutil is not None:
            return round(float(_psutil.cpu_percent(interval=None)), 1)
        return 0.0
    idle = _FILETIME()
    kernel = _FILETIME()
    user = _FILETIME()
    if not _kernel32.GetSystemTimes(
        ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)
    ):
        return 0.0
    current = (_ft(idle), _ft(kernel), _ft(user))
    with _lock:
        previous = _prev_cpu
        _prev_cpu = current
    if previous is None:
        return 0.0
    idle_delta = current[0] - previous[0]
    total_delta = (current[1] - previous[1]) + (current[2] - previous[2])
    if total_delta <= 0:
        return 0.0
    busy = total_delta - idle_delta
    return round(max(0.0, min(100.0, busy * 100.0 / total_delta)), 1)


def memory() -> dict:
    """Return total/used/percent physical memory in GB."""
    if os.name == "nt":
        status = _MEMORYSTATUSEX()
        status.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
        if _kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            total = float(status.ullTotalPhys) / (1024 ** 3)
            avail = float(status.ullAvailPhys) / (1024 ** 3)
            used = max(0.0, total - avail)
            return {
                "total_gb": round(total, 2),
                "used_gb": round(used, 2),
                "pct": round(used * 100.0 / total, 1) if total else 0.0,
            }
    if _psutil is not None:
        vm = _psutil.virtual_memory()
        return {
            "total_gb": round(vm.total / 1024 ** 3, 2),
            "used_gb": round(vm.used / 1024 ** 3, 2),
            "pct": round(float(vm.percent), 1),
        }
    return {"total_gb": 0.0, "used_gb": 0.0, "pct": 0.0}


def gpu() -> dict:
    """Return GPU utilization / VRAM from nvidia-smi (or zeros)."""
    try:
        result = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=utilization.gpu,memory.used,memory.total",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=4,
        )
        line = (result.stdout or "").strip().splitlines()[0]
        parts = [part.strip() for part in line.split(",")]
        return {
            "available": True,
            "util_pct": round(float(parts[0]), 1),
            "used_mb": round(float(parts[1]), 1),
            "total_mb": round(float(parts[2]), 1),
        }
    except Exception:  # noqa: BLE001 - GPU metrics are optional
        return {"available": False, "util_pct": 0.0, "used_mb": 0.0, "total_mb": 0.0}


def process_usage_many(groups: dict[str, list[str]]) -> dict[str, dict]:
    """Aggregate CPU/RSS for several process groups in one psutil pass.

    Fetching `memory_info` for every process is slow (~0.6s); filtering by name
    first and only then reading CPU/RSS is ~100x faster on Windows.
    """
    empty = {key: {"cpu_pct": 0.0, "rss_mb": 0.0} for key in groups}
    if _psutil is None:
        return empty
    lookup: dict[str, str] = {}
    for key, names in groups.items():
        for name in names:
            lookup[name.lower()] = key
    totals = {key: [0.0, 0] for key in groups}
    for proc in _psutil.process_iter(["name"]):
        try:
            name = str(proc.info.get("name") or "").lower()
            key = lookup.get(name)
            if key is None:
                continue
            totals[key][0] += float(proc.cpu_percent(interval=None) or 0.0)
            totals[key][1] += int(proc.memory_info().rss or 0)
        except Exception:  # noqa: BLE001 - a process may exit mid-iteration
            continue
    return {
        key: {
            "cpu_pct": round(totals[key][0], 1),
            "rss_mb": round(totals[key][1] / (1024 ** 2), 1),
        }
        for key in groups
    }


def process_usage(names: list[str]) -> dict:
    """Aggregate CPU/RSS for processes whose image name matches `names`."""
    return process_usage_many({"group": names})["group"]


def system() -> dict:
    mem = memory()
    g = gpu()
    return {
        "cpu_pct": cpu_percent(),
        "ram_used_gb": mem["used_gb"],
        "ram_total_gb": mem["total_gb"],
        "ram_pct": mem["pct"],
        "gpu_pct": g["util_pct"],
        "vram_used_mb": g["used_mb"],
        "vram_total_mb": g["total_mb"],
        "gpu_available": g["available"],
    }
