"""Keep the local judge alive — and make sure it is actually usable.

The old guard only checked `/api/version`. That endpoint answers 200 even when
the model registry is empty, so the guard happily printed "ollama is back"
while every judge call returned 404. This version:

- checks `/api/tags` (the API health that matters for the judge),
- verifies the expected model when one is supplied,
- never spawns a second Ollama process when one is already running,
- does not restart a healthy API just because a model is missing,
- backs off on repeated failures instead of restarting every 45 seconds.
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
LOGS = Path(__file__).resolve().parents[1] / "logs"
PAUSE = LOGS / "guard.pause"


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


def models(timeout: float = 4.0) -> list[dict] | None:
    """Return the local model list, or None when the API is unreachable."""
    try:
        with urllib.request.urlopen(BASE + "/api/tags", timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
    except Exception:  # noqa: BLE001 - health check must never crash the watcher
        return None
    items = data.get("models")
    return items if isinstance(items, list) else []


def is_up(timeout: float = 4.0) -> bool:
    """True when the API answers AND the model registry is readable."""
    return models(timeout) is not None


def is_ready(model: str | None = None, timeout: float = 4.0) -> tuple[bool, str]:
    """Check the API and, when model is set, that the model is installed."""
    items = models(timeout)
    if items is None:
        return False, f"Ollama unreachable at {BASE}"
    names = [str(item.get("name") or "") for item in items if isinstance(item, dict)]
    if not model:
        if not names:
            return False, "Ollama is up but the model registry is empty"
        return True, f"Ollama ready ({len(names)} local model(s): {', '.join(names)})"
    if model not in names:
        return False, f"model {model!r} missing; installed: {', '.join(names) or 'none'}"
    return True, f"{model} ready ({len(names)} local models)"


def _process_running(image: str) -> bool:
    """Best-effort Windows process check without adding a dependency."""
    if os.name != "nt":
        return False
    try:
        result = subprocess.run(
            ["tasklist", "/FI", f"IMAGENAME eq {image}", "/NH"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=8,
        )
    except Exception:  # noqa: BLE001
        return False
    return image.lower() in (result.stdout or "").lower()


def _ollama_process_running() -> bool:
    return _process_running("ollama app.exe") or _process_running("ollama.exe")


def start_app() -> bool:
    """Start Ollama only when no Ollama process is already alive."""
    if _ollama_process_running():
        print("[guard] an Ollama process is already running; not spawning another")
        return False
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


def ensure(timeout: float = 25.0, model: str | None = None) -> bool:
    """Return True only when the API is up and the model is usable.

    A live API with a missing model is *not* restarted: restarting cannot
    recreate a model, and it only drops keep-alive/loaded models. It is
    reported as not ready instead.
    """
    if is_up():
        ok, detail = is_ready(model)
        if ok:
            return True
        print(f"[guard] ollama is up but not ready: {detail}")
        return False

    print("[guard] ollama is down — restarting ...")
    if _ollama_process_running():
        print("[guard] ollama process exists but the API is down; waiting for it")
    else:
        start_app()

    deadline = time.time() + timeout
    last = ""
    while time.time() < deadline:
        time.sleep(1.5)
        if is_up():
            ok, detail = is_ready(model)
            if ok:
                print("[guard] ollama is back and ready")
                return True
            last = detail
    print(f"[guard] restart timed out ({last or 'API did not become ready'})")
    return False


def watch(interval: int = 60, model: str | None = None) -> None:
    """Watch forever with exponential backoff on repeated failures."""
    failures = 0
    delay = max(15, int(interval))
    print(f"[guard] watching {BASE} every {delay}s" + (f"; model={model}" if model else ""))
    paused = False
    while True:
        if PAUSE.exists():
            if not paused:
                print(f"[guard] paused by {PAUSE} — not restarting Ollama")
                paused = True
            try:
                time.sleep(max(15, int(interval)))
            except KeyboardInterrupt:
                print("\n[guard] stopped")
                return
            continue
        paused = False
        try:
            ok = ensure(model=model)
        except KeyboardInterrupt:
            print("\n[guard] stopped")
            return
        except Exception as exc:  # noqa: BLE001 - keep the watcher alive
            print(f"[guard] error: {exc}")
            ok = False
        if ok:
            failures = 0
            delay = max(15, int(interval))
        else:
            failures += 1
            delay = min(300, max(15, int(interval)) * (2 ** min(failures, 4)))
        print(f"[guard] next check in {delay}s")
        try:
            time.sleep(delay)
        except KeyboardInterrupt:
            print("\n[guard] stopped")
            return
