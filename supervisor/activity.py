"""Live activity log for the local judge (Ollama).

Every `Judge.ask` / `Judge.verdict` call is recorded here so the activity panel
can show, in real time, that Ollama is actually working when the supervisor
asks it to review a step or a plan.
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

LOGS = Path(__file__).resolve().parents[1] / "logs"
ACTIVITY = LOGS / "ollama-activity.jsonl"
STATUS = LOGS / "ollama-status.json"
_lock = threading.Lock()


def _write_status(data: dict) -> None:
    LOGS.mkdir(parents=True, exist_ok=True)
    with _lock:
        tmp = STATUS.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        tmp.replace(STATUS)


def begin(kind: str, model: str) -> None:
    _write_status({"working": True, "kind": kind, "model": model, "started_at": time.time()})


def end(
    kind: str,
    model: str,
    ok: bool,
    verdict: str,
    confidence: float,
    latency_s: float,
    detail: str,
    **extra,
) -> None:
    event = {
        "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
        "model": model,
        "kind": kind,
        "ok": ok,
        "verdict": verdict,
        "confidence": round(float(confidence), 2),
        "latency_s": round(float(latency_s), 2),
        "detail": (detail or "")[:220],
    }
    # Optional metrics (token counts, durations, …). Never let a caller
    # overwrite the fixed keys above.
    for key, value in extra.items():
        if key not in event and value is not None:
            event[key] = value
    LOGS.mkdir(parents=True, exist_ok=True)
    with _lock:
        with ACTIVITY.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(event, ensure_ascii=False) + "\n")
    _write_status({"working": False, "last": event, "updated_at": time.time()})


def note(kind: str, detail: str, model: str = "", ok: bool = True, **extra) -> None:
    """Record a lifecycle event without pretending it was a judge call."""
    end(kind, model, ok, "info" if ok else "error", 0.0, 0.0, detail, **extra)


def recent(limit: int = 60) -> list[dict]:
    if not ACTIVITY.is_file():
        return []
    try:
        lines = ACTIVITY.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    out = []
    for line in lines[-limit:]:
        if not line.strip():
            continue
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def status() -> dict:
    if STATUS.is_file():
        try:
            return json.loads(STATUS.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
    return {"working": False}
