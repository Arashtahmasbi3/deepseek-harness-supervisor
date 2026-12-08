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


def _close_dsh_hosts() -> int:
    """Close any other DeepSeek Harness host sharing this `.dsh` home.

    Two hosts (the desktop app, an older `dsh web`, …) writing to the same home
    corrupt the session log. The boot therefore closes them before it starts its
    own web host, so the new host is the only writer. Returns how many were closed.
    """
    script = (
        "$p = Get-CimInstance Win32_Process | "
        "Where-Object { $_.Name -eq 'DeepSeek Harness.exe' -or $_.Name -eq 'dsh.exe' }; "
        "$n = $p.Count; "
        "$p | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }; "
        "Write-Output $n"
    )
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
        )
        return int(result.stdout.strip() or 0)
    except Exception:  # noqa: BLE001
        return 0


def boot(
    port: int = 3080,
    open_browser: bool = True,
    kill_hosts: bool = True,
    start_guard: bool = True,
    start_watch: bool = True,
    guard_model: str = "qwen3:4b",
) -> int:
    print("=" * 58)
    print("  boot: Ollama + guard + observer + sync + panel + browser UI")
    print("=" * 58)

    print("[1/8] closing any other DeepSeek Harness host (protect the log) ...")
    if kill_hosts:
        closed = _close_dsh_hosts()
        if closed:
            print(f"  closed {closed} DeepSeek Harness process(es)")
        else:
            print("  no other host running")
    else:
        print("  skipped (--no-kill)")

    print(f"[2/8] checking the local judge (model {guard_model}) ...")
    from . import guard

    if guard.ensure(model=guard_model):
        print("  ollama: ready")
    else:
        print("  ollama: NOT available — the judge will report unavailable")

    print("[3/8] starting the guard (auto-restart; pause with logs/guard.pause) ...")
    if start_guard:
        _kill_existing("guard", "supervisor guard")
        _spawn(
            "guard",
            ["-m", "supervisor", "guard", "--interval", "60", "--model", guard_model],
        )
    else:
        print("  skipped (--no-guard)")

    print("[4/8] starting sync watcher ...")
    _kill_existing("sync", "supervisor sync-all")
    _spawn("sync", ["-m", "supervisor", "sync-all", "--watch", "--interval", "15"])

    print("[5/8] starting the project observer (watch) ...")
    if start_watch:
        _kill_existing("watch", "supervisor watch")
        _spawn("watch", ["-m", "supervisor", "watch", "--interval", "15"])
    else:
        print("  skipped (--no-watch)")

    print("[6/8] starting the token proxy (http://127.0.0.1:11435) ...")
    _kill_existing("proxy", "supervisor proxy")
    _spawn("proxy", ["-m", "supervisor", "proxy", "--port", "11435"])

    print("[7/8] starting the Ollama activity panel (http://127.0.0.1:8771/) ...")
    _kill_existing("panel", "supervisor panel")
    _spawn("panel", ["-m", "supervisor", "panel", "--port", "8771"])

    print("[8/8] starting the web host and opening both panels in the browser ...")
    import time
    import webbrowser

    if open_browser:
        time.sleep(1.0)  # let the panel bind its port before opening the tab
        webbrowser.open("http://127.0.0.1:8771/")
    from .weblaunch import launch

    return launch(port=port, open_browser=open_browser)
