"""Keep the local judge alive.

Ollama died twice today on its own; every death turned a supervisor tick into
"judge unavailable" and the loop stalled. This guard checks the API every
`interval` seconds and restarts the app when it is down.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
import urllib.request
from pathlib import Path

BASE = "http://127.0.0.1:11434"


def _resolve() -> list[str] | None:
    """Find a way to start Ollama without hard-coding one machine's path."""
    from_env = os.environ.get("OLLAMA_APP")
    if from_env and Path(from_env).is_file():
        return [from_env]
    localapp = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama"
    app = localapp / "ollama app.exe"
    if app.is_file():
        return [str(app)]
    cli = shutil.which("ollama")
    if cli:
        return [cli, "serve"]
    return None


def is_up(timeout: float = 4.0) -> bool:
    try:
        with urllib.request.urlopen(BASE + "/api/version", timeout=timeout) as response:
            json.loads(response.read().decode("utf-8"))
        return True
    except Exception:  # noqa: BLE001
        return False


def start_app() -> bool:
    command = _resolve()
    if command is None:
        print(
            "[guard] ollama executable not found. Set OLLAMA_APP to the binary "
            "path or install Ollama, then start it manually."
        )
        return False
    try:
        subprocess.Popen(
            command,
            cwd=str(Path(command[0]).parent),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return True
    except OSError as exc:
        print(f"[guard] could not start ollama: {exc}")
        return False


def ensure(timeout: float = 25.0) -> bool:
    """Return True when the API answers, restarting the app if needed."""
    if is_up():
        return True
    print("[guard] ollama is down — restarting ...")
    start_app()
    deadline = time.time() + timeout
    while time.time() < deadline:
        time.sleep(1.5)
        if is_up():
            print("[guard] ollama is back")
            return True
    print("[guard] restart timed out")
    return False


def watch(interval: int = 60) -> None:
    print(f"[guard] watching {BASE} every {interval}s")
    while True:
        try:
            ensure()
        except KeyboardInterrupt:
            print("\n[guard] stopped")
            return
        except Exception as exc:  # noqa: BLE001
            print(f"[guard] error: {exc}")
        time.sleep(max(15, interval))
