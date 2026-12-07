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


def _pidfile(name: str) -> Path:
    LOGS.mkdir(parents=True, exist_ok=True)
    return LOGS / f"{name}.pid"


def _kill_existing(name: str, marker: str) -> None:
    """Stop only the process this boot started before, by its recorded PID.

    The recorded PID is verified against a command-line marker so a reused PID
    (or an unrelated same-named process) is never killed.
    """
    pidfile = _pidfile(name)
    if not pidfile.exists():
        return
    try:
        pid = int(pidfile.read_text(encoding="utf-8").strip() or "0")
    except ValueError:
        pid = 0
    pidfile.unlink(missing_ok=True)
    if pid <= 0:
        return
    script = (
        f"$p = Get-CimInstance Win32_Process -Filter \"ProcessId={pid}\"; "
        f"if ($p -and $p.CommandLine -like '*{marker}*') "
        f"{{ Stop-Process -Id {pid} -Force -ErrorAction SilentlyContinue }}"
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
    proc = subprocess.Popen(
        [PYTHON, "-u", *args],
        cwd=str(ROOT),
        stdout=log,
        stderr=subprocess.STDOUT,
        creationflags=flags,
    )
    _pidfile(name).write_text(str(proc.pid), encoding="utf-8")
    print(f"  started {name} (pid {proc.pid})")


def boot(port: int = 3080, open_browser: bool = True) -> int:
    print("=" * 58)
    print("  boot: Ollama + sync + panel + browser UI")
    print("=" * 58)

    print("[1/4] checking the local judge ...")
    from . import guard

    if guard.ensure():
        print("  ollama: ready")
    else:
        print("  ollama: NOT available — the judge will report unavailable")

    # NOTE: we deliberately do NOT start the guard watcher here. The guard
    # auto-restarts Ollama when it is down, which annoyed the user: closing
    # Ollama made it reappear within 45s. Run `python -m supervisor guard`
    # manually only if you really want that behaviour back.
    print("[2/4] starting sync watcher ...")
    _kill_existing("sync", "supervisor sync-all")
    _spawn("sync", ["-m", "supervisor", "sync-all", "--watch", "--interval", "15"])

    print("[3/4] starting the Ollama activity panel (http://127.0.0.1:8771/) ...")
    _kill_existing("panel", "supervisor panel")
    _spawn("panel", ["-m", "supervisor", "panel", "--port", "8771"])

    print("[4/4] starting the web host and opening both panels in the browser ...")
    import time
    import webbrowser

    if open_browser:
        time.sleep(1.0)  # let the panel bind its port before opening the tab
        webbrowser.open("http://127.0.0.1:8771/")
    from .weblaunch import launch

    return launch(port=port, open_browser=open_browser)
