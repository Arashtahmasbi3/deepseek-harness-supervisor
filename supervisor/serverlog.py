"""Incremental parser for Ollama's GIN server log.

The panel only used to see `Judge` calls. The server log is the only place that
shows *all* requests (the app, CLI, curl, model loads, 404s, bad manifests).
This parser keeps a byte offset and never re-reads the whole file.
"""

from __future__ import annotations

import os
import re
import threading
from pathlib import Path

GIN_RE = re.compile(
    r"^\[GIN\]\s+(\d{4}/\d{2}/\d{2})\s+-\s+(\d{2}:\d{2}:\d{2})\s+"
    r"\|\s+(\d{3})\s+\|\s+([0-9.]+)\s*([A-Za-zÂµ]+)\s+\|\s+([^|]+?)\s+\|\s+"
    r"(\w+)\s+\"([^\"]*)\""
)

MODEL_PATHS = {
    "/api/chat",
    "/api/show",
    "/api/tags",
    "/api/ps",
    "/api/generate",
    "/api/embed",
    "/api/pull",
    "/api/create",
}

# Requests that should create a visible heartbeat in the dashboard. Tags/ps are
# excluded so the panel's own polling does not look like user activity.
HEARTBEAT_PATHS = {
    "/api/chat",
    "/api/generate",
    "/api/show",
    "/v1/chat/completions",
    "/v1/completions",
}


def _seconds(value: str, unit: str) -> float:
    try:
        number = float(value)
    except ValueError:
        return 0.0
    unit = (unit or "s").replace("Â", "").replace("â", "").lower()
    if unit.startswith("µ") or unit.startswith("u"):
        return number / 1_000_000.0
    if unit == "ns":
        return number / 1_000_000_000.0
    if unit == "ms":
        return number / 1_000.0
    return number


class ServerLog:
    def __init__(self, path: Path | None = None):
        base = Path(os.environ.get("LOCALAPPDATA", "")) / "Ollama" / "server.log"
        self.path = Path(path) if path else base
        self._lock = threading.Lock()
        self._offset = 0
        self._identity: tuple[int, int] | None = None
        self.requests: dict[str, int] = {}
        self.errors_by_path: dict[str, int] = {}
        self.total = 0
        self.errors = 0
        self.bad_manifest = 0
        self.corrupt = 0
        self.last_error = ""
        self.last_model_error = ""
        self.chat_latencies: list[float] = []
        self.recent_requests: list[dict] = []
        self.warnings = 0
        self.last_ts = ""

    def _reset(self) -> None:
        self._offset = 0
        self._identity = None
        self.requests = {}
        self.errors_by_path = {}
        self.total = 0
        self.errors = 0
        self.bad_manifest = 0
        self.corrupt = 0
        self.last_error = ""
        self.last_model_error = ""
        self.chat_latencies = []
        self.recent_requests = []
        self.warnings = 0
        self.last_ts = ""

    def poll(self) -> None:
        with self._lock:
            if not self.path.is_file():
                return
            try:
                stat = self.path.stat()
            except OSError:
                return
            identity = (stat.st_dev, stat.st_ino)
            if self._identity != identity or stat.st_size < self._offset:
                self._reset()
                self._identity = identity
            if stat.st_size == self._offset:
                return
            try:
                with self.path.open("r", encoding="utf-8", errors="replace") as handle:
                    handle.seek(self._offset)
                    chunk = handle.read()
                    self._offset = handle.tell()
            except OSError:
                return
            for line in chunk.splitlines():
                self._consume(line)

    def _consume(self, line: str) -> None:
        if "bad manifest" in line:
            self.bad_manifest += 1
            self.last_error = line.strip()[:300]
            self.last_model_error = self.last_error
        if "corrupt manifests" in line:
            self.corrupt += 1
            self.last_error = line.strip()[:300]
            self.last_model_error = self.last_error
        if "level=ERROR" in line:
            self.errors += 1
            self.last_error = line.strip()[:300]
        if "level=WARN" in line:
            self.warnings += 1

        match = GIN_RE.match(line)
        if not match:
            return
        _date, clock, status_text, duration, unit, _client, method, path = match.groups()
        status = int(status_text)
        path = path.split("?", 1)[0]
        self.total += 1
        self.requests[path] = self.requests.get(path, 0) + 1
        self.last_ts = f"{_date} {clock}"
        if status >= 400:
            self.errors += 1
            self.errors_by_path[path] = self.errors_by_path.get(path, 0) + 1
            message = f"{status} {method} {path}"
            if path in MODEL_PATHS:
                self.last_model_error = message
            else:
                self.last_error = message
        if path == "/api/chat" and status == 200:
            self.chat_latencies.append(round(_seconds(duration, unit), 3))
            self.chat_latencies = self.chat_latencies[-100:]
        if path in HEARTBEAT_PATHS:
            self.recent_requests.append(
                {
                    "ts": f"{_date.replace('/', '-')} {clock}",
                    "path": path,
                    "method": method,
                    "status": status,
                    "duration_s": round(_seconds(duration, unit), 3),
                    "ok": status < 400,
                }
            )
            self.recent_requests = self.recent_requests[-100:]

    def snapshot(self) -> dict:
        with self._lock:
            model_errors = sum(
                count for path, count in self.errors_by_path.items() if path in MODEL_PATHS
            )
            all_http_errors = sum(self.errors_by_path.values())
            return {
                "path": str(self.path),
                "total": self.total,
                "errors": self.errors,
                "model_errors": model_errors,
                "cloud_errors": max(0, all_http_errors - model_errors),
                "errors_by_path": dict(self.errors_by_path),
                "bad_manifest": self.bad_manifest,
                "corrupt": self.corrupt,
                "warnings": self.warnings,
                "last_error": self.last_error,
                "last_model_error": self.last_model_error,
                "last_ts": self.last_ts,
                "requests": dict(self.requests),
                "chat_count": self.requests.get("/api/chat", 0),
                "chat_latencies": list(self.chat_latencies[-30:]),
                "recent_requests": list(self.recent_requests[-100:]),
            }
