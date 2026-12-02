"""One-click boot: Ollama + guards + sync + browser UI.

`web.cmd` calls this. Everything a fresh machine needs is started here:
  1. the local judge (Ollama) is ensured and restarted if it died
  2. the guard and the chat synchroniser run alongside
  3. the DSH web host starts and the tokenised URL opens in the browser
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOGS = ROOT / "logs"
PYTHON = sys.executable


def _kill_existing(pattern: str) -> None:
    """Stop a previous instance so the boot is idempotent."""
    script = (
        "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | "
        f"Where-Object {{ $_.CommandLine -like '*{pattern}*' }} | "
        "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
    )
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True,
            timeout=30,
        )
    except Exception:  # noqa: BLE001
        pass


def _spawn(name: str, args: list[str]) -> None:
    LOGS.mkdir(parents=True, exist_ok=True)
    log = (LOGS / f"{name}.log").open("a", encoding="utf-8")
    flags = 0
    if os.name == "nt":
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.Popen(
        [PYTHON, "-u", *args],
        cwd=str(ROOT),
        stdout=log,
        stderr=subprocess.STDOUT,
        creationflags=flags,
    )
    print(f"  started {name}")


def boot(port: int = 3080, open_browser: bool = True) -> int:
    print("=" * 58)
    print("  boot: Ollama + guard + sync + browser UI")
    print("=" * 58)

    print("[1/4] checking the local judge ...")
    from . import guard

    if guard.ensure():
        print("  ollama: ready")
    else:
        print("  ollama: NOT available — the judge will report unavailable")

    print("[2/4] restarting watchers ...")
    _kill_existing("supervisor guard")
    _kill_existing("supervisor sync-all")
    _spawn("guard", ["-m", "supervisor", "guard", "--interval", "45"])
    _spawn("sync", ["-m", "supervisor", "sync-all", "--watch", "--interval", "15"])

    print("[3/4] starting the web host ...")
    print("[4/4] opening the tokenised URL in the browser")
    from .weblaunch import launch

    return launch(port=port, open_browser=open_browser)
