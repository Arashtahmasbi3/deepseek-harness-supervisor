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
import uuid
from pathlib import Path

from .procs import ProcessRegistry

ROOT = Path(__file__).resolve().parents[1]
LOGS = ROOT / "logs"
PYTHON = sys.executable


def _pidfile(name: str) -> Path:
    LOGS.mkdir(parents=True, exist_ok=True)
    return LOGS / f"{name}.pid"


def _kill_existing(name: str, registry: ProcessRegistry) -> None:
    """Stop only a process this registry proves we own.

    The old implementation also matched a command-line marker and killed by
    PID. Now ownership = registry entry + matching process start time. A stale
    PID file is removed but never used to kill an unowned process.
    """
    pidfile = _pidfile(name)
    if pidfile.exists():
        pidfile.unlink(missing_ok=True)
    entry = registry.owned(name)
    if entry is None:
        return
    registry.terminate(name)


def _spawn(name: str, args: list[str], registry: ProcessRegistry) -> None:
    LOGS.mkdir(parents=True, exist_ok=True)
    log = (LOGS / f"{name}.log").open("a", encoding="utf-8")
    flags = 0
    if os.name == "nt":
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.Popen(
            [PYTHON, "-u", *args],
            cwd=str(ROOT),
            stdout=log,
            stderr=subprocess.STDOUT,
            creationflags=flags,
        )
    except OSError as exc:
        print(f"  FAILED to start {name}: {exc}")
        return
    registry.register(name, proc, parent_pid=os.getpid(), kind="service",
                      parent_run_id=registry.run_id)
    _pidfile(name).write_text(str(proc.pid), encoding="utf-8")
    print(f"  started {name} (pid {proc.pid}, run {registry.run_id[:8]})")

def boot(
    port: int = 3080,
    open_browser: bool = True,
    kill_hosts: bool = True,
    start_guard: bool = True,
    start_watch: bool = True,
    start_scheduler: bool = False,
    scheduler_max_concurrency: int = 1,
    guard_model: str = "qwen3:4b",
) -> int:
    print("=" * 58)
    print("  boot: Ollama + guard + observer + sync + panel + browser UI")
    print("=" * 58)

    run_id = uuid.uuid4().hex
    registry = ProcessRegistry(run_id=run_id)
    registry.prune_stale()
    leftovers = registry.leftovers()
    print("[1/8] external DeepSeek Harness hosts are left untouched.")
    if kill_hosts:
        print("  note: kill-all was removed; only supervisor-owned processes are managed.")
    if leftovers:
        print("  leftover supervisor processes from a previous run: " + ", ".join(sorted(leftovers)))
    else:
        print("  no leftover supervisor-owned process")

    print(f"[2/8] checking the local judge (model {guard_model}) ...")
    from . import guard

    if guard.ensure(model=guard_model):
        print("  ollama: ready")
    else:
        print("  ollama: NOT available — the judge will report unavailable")

    print("[3/8] starting the guard (auto-restart; pause with logs/guard.pause) ...")
    if start_guard:
        _kill_existing("guard", registry)
        _spawn(
            "guard",
            ["-m", "supervisor", "guard", "--interval", "60", "--model", guard_model],
            registry,
        )
    else:
        print("  skipped (--no-guard)")

    print("[4/8] starting sync watcher ...")
    _kill_existing("sync", registry)
    _spawn("sync", ["-m", "supervisor", "sync-all", "--watch", "--interval", "15"], registry)

    print("[5/8] starting the project observer (watch) ...")
    if start_watch:
        _kill_existing("watch", registry)
        _spawn("watch", ["-m", "supervisor", "watch", "--interval", "15"], registry)
    else:
        print("  skipped (--no-watch)")

    if start_scheduler:
        print("  starting the opt-in scheduler (executes queued projects) ...")
        _kill_existing("scheduler", registry)
        _spawn(
            "scheduler",
            ["-m", "supervisor", "scheduler", "--watch",
             "--max-concurrency", str(max(1, scheduler_max_concurrency))],
            registry,
        )
    else:
        print("  scheduler: off (opt-in via --scheduler)")

    print("[6/8] starting the token proxy (http://127.0.0.1:11435) ...")
    _kill_existing("proxy", registry)
    _spawn("proxy", ["-m", "supervisor", "proxy", "--port", "11435"], registry)

    print("[7/8] starting the Ollama activity panel (http://127.0.0.1:8771/) ...")
    _kill_existing("panel", registry)
    _spawn("panel", ["-m", "supervisor", "panel", "--port", "8771"], registry)

    print("[8/8] starting the web host and opening both panels in the browser ...")
    import time
    import webbrowser

    _kill_existing("web", registry)
    if open_browser:
        time.sleep(1.0)  # let the panel bind its port before opening the tab
        webbrowser.open("http://127.0.0.1:8771/")
    from .weblaunch import launch

    def on_web_start(proc) -> None:
        registry.register("web", proc, parent_pid=os.getpid(), kind="web",
                          parent_run_id=run_id)

    try:
        return launch(
            port=port,
            open_browser=open_browser,
            on_start=on_web_start,
            on_exit=lambda: registry.unregister("web"),
        )
    finally:
        # The web host is the foreground process. When it exits, stop only the
        # services this boot started; user-owned DSH processes are untouched.
        stopped = registry.terminate_all_owned()
        if stopped:
            print("  stopped supervisor-owned: " + ", ".join(stopped))
