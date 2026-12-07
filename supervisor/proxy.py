"""Optional token-capturing proxy for every Ollama client.

Judge traffic goes straight to :11434 and is already instrumented. This proxy
listens on :11435 and forwards to :11434 so the Ollama app, CLI, curl, Cline,
etc. can also be measured. It records token counts to a separate JSONL file;
the live telemetry merges those events with the Judge activity log.

    python -m supervisor proxy --port 11435
    # then point a client at http://127.0.0.1:11435
"""

from __future__ import annotations

import http.client
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

LOGS = Path(__file__).resolve().parents[1] / "logs"
PROXY_LOG = LOGS / "ollama-proxy.jsonl"
UPSTREAM_HOST = "127.0.0.1"
UPSTREAM_PORT = 11434
_lock = threading.Lock()


def _num(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def ollama_usage(payload: dict) -> tuple[int, int, str]:
    """Return (prompt, eval, model) from an Ollama chat/generate object."""
    model = str(payload.get("model") or "")
    if "prompt_eval_count" in payload or "eval_count" in payload:
        return (
            _num(payload.get("prompt_eval_count")),
            _num(payload.get("eval_count")),
            model,
        )
    return 0, 0, model


def openai_usage(payload: dict) -> tuple[int, int, str]:
    usage = payload.get("usage") or {}
    model = str(payload.get("model") or "")
    return (
        _num(usage.get("prompt_tokens")),
        _num(usage.get("completion_tokens")),
        model,
    )


def _json_body(body: bytes):
    if not body:
        return None
    try:
        value = json.loads(body.decode("utf-8", "replace"))
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def _stream_from_body(body: bytes) -> bool:
    payload = _json_body(body)
    return bool(payload and payload.get("stream") is True)


def _parse_usage(path: str, content_type: str, body: bytes) -> tuple[int, int, str]:
    text = body.decode("utf-8", "replace")
    prompt = evaluation = 0
    model = ""
    if "text/event-stream" in content_type or text.lstrip().startswith("data:"):
        for line in text.splitlines():
            line = line.strip()
            if not line.startswith("data:"):
                continue
            chunk = line[5:].strip()
            if chunk in {"", "[DONE]"}:
                continue
            try:
                payload = json.loads(chunk)
            except ValueError:
                continue
            if not isinstance(payload, dict):
                continue
            p, e, m = openai_usage(payload)
            prompt, evaluation, model = p or prompt, e or evaluation, m or model
        return prompt, evaluation, model
    if path.startswith("/v1/"):
        payload = _json_body(body) or {}
        return openai_usage(payload)
    # Ollama NDJSON: the final object carries the counters.
    for line in text.splitlines():
        try:
            payload = json.loads(line)
        except ValueError:
            continue
        if isinstance(payload, dict):
            p, e, m = ollama_usage(payload)
            prompt, evaluation, model = p or prompt, e or evaluation, m or model
    return prompt, evaluation, model


def record(path: str, status: int, latency_s: float, prompt: int, evaluation: int, model: str, stream: bool) -> None:
    if not any(part in path for part in ("/api/chat", "/api/generate", "/v1/chat/completions", "/v1/completions")):
        return
    event = {
        "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
        "model": model,
        "kind": "proxy",
        "path": path.split("?", 1)[0],
        "ok": status < 400,
        "verdict": "info" if status < 400 else "error",
        "latency_s": round(float(latency_s), 2),
        "prompt_eval_count": prompt,
        "eval_count": evaluation,
        "stream": bool(stream),
        "detail": f"{status} {path.split('?', 1)[0]}",
    }
    LOGS.mkdir(parents=True, exist_ok=True)
    with _lock:
        with PROXY_LOG.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(event, ensure_ascii=False) + "\n")


def recent(limit: int = 120) -> list[dict]:
    if not PROXY_LOG.is_file():
        return []
    try:
        lines = PROXY_LOG.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    out = []
    for line in lines[-limit:]:
        try:
            value = json.loads(line)
        except ValueError:
            continue
        if isinstance(value, dict):
            out.append(value)
    return out


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def _body(self) -> bytes:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        return self.rfile.read(length) if length else b""

    def _forward(self) -> None:
        body = self._body()
        upstream_path = self.path
        started = time.monotonic()
        connection = http.client.HTTPConnection(UPSTREAM_HOST, UPSTREAM_PORT, timeout=300)
        headers = {}
        for key, value in self.headers.items():
            lower = key.lower()
            if lower in {"host", "content-length", "connection", "accept-encoding", "transfer-encoding"}:
                continue
            headers[key] = value
        headers["Accept-Encoding"] = "identity"
        try:
            connection.request(self.command, upstream_path, body=body or None, headers=headers)
            response = connection.getresponse()
            content_type = response.getheader("Content-Type", "application/json")
            stream = _stream_from_body(body) or "ndjson" in content_type or "event-stream" in content_type
            if stream:
                self.send_response(response.status)
                self.send_header("Content-Type", content_type)
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Connection", "close")
                self.end_headers()
                chunks = []
                while True:
                    chunk = response.read(4096)
                    if not chunk:
                        break
                    chunks.append(chunk)
                    self.wfile.write(chunk)
                    self.wfile.flush()
                payload = b"".join(chunks)
            else:
                payload = response.read()
                self.send_response(response.status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
            prompt, evaluation, model = _parse_usage(upstream_path, content_type, payload)
            record(upstream_path, response.status, time.monotonic() - started, prompt, evaluation, model, stream)
        except Exception as exc:  # noqa: BLE001 - return a clear 502 to the client
            try:
                message = json.dumps({"error": f"proxy upstream failed: {exc}"}).encode("utf-8")
                self.send_response(502)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(message)))
                self.end_headers()
                self.wfile.write(message)
            except Exception:
                pass
        finally:
            connection.close()

    do_GET = _forward
    do_POST = _forward
    do_PUT = _forward
    do_DELETE = _forward
    do_HEAD = _forward

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.end_headers()

    def log_message(self, *args):
        pass


def serve(port: int = 11435) -> int:
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"[proxy] http://127.0.0.1:{port} -> http://{UPSTREAM_HOST}:{UPSTREAM_PORT}")
    print("[proxy] point clients at this port; token counts go to logs/ollama-proxy.jsonl")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0
