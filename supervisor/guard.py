"""Keep the local judge alive.

Ollama died twice today on its own; every death turned a supervisor tick into
"judge unavailable" and the loop stalled. This guard checks the API every
`interval` seconds and restarts the app when it is down.
"""

from __future__ import annotations

import json
import subprocess
import time
import urllib.request
from pathlib import Path

OLLAMA_APP = Path(r"C:\Users\Arash\AppData\Local\Programs\Ollama\ollama app.exe")
BASE = "http://127.0.0.1:11434"


def is_up(timeout: float = 4.0) -> bool:
    try:
        with urllib.request.urlopen(BASE + "/api/version", timeout=timeout) as response:
            json.loads(response.read().decode("utf-8"))
        return True
    except Exception:  # noqa: BLE001
        return False


def start_app() -> bool:
    if not OLLAMA_APP.is_file():
        return False
    try:
        subprocess.Popen(
            [str(OLLAMA_APP)],
            cwd=str(OLLAMA_APP.parent),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return True
    except OSError:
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
