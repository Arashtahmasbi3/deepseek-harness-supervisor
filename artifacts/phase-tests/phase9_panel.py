"""Real Phase 9 proof: dashboard control API + token/Origin/Host enforcement."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import supervisor.settings as settings  # noqa: E402
from supervisor import ollama_panel, projects_api  # noqa: E402

OUT = ROOT / "artifacts" / "phase-tests" / "phase9-panel.json"


def call(port: int, method: str, path: str, body: str = "", headers: dict | None = None) -> dict:
    conn = HTTPConnection("127.0.0.1", port, timeout=5)
    conn.request(method, path, body=body, headers={"Host": f"127.0.0.1:{port}", **(headers or {})})
    response = conn.getresponse()
    text = response.read().decode("utf-8", "replace")
    conn.close()
    try:
        payload = json.loads(text)
    except ValueError:
        payload = text[:200]
    return {"status": response.status, "body": payload}


def main() -> int:
    base = Path(tempfile.mkdtemp(prefix="phase9-panel-"))
    settings.ROOT = base
    projects_api.ROOT = base
    (base / "projects").mkdir(parents=True, exist_ok=True)
    token = "phase9-secret"
    os.environ["SUPERVISOR_PANEL_TOKEN"] = token
    server = ThreadingHTTPServer(("127.0.0.1", 0), ollama_panel.Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    try:
        projects = call(port, "GET", "/api/projects")
        no_token = call(port, "POST", "/api/approve", "{}")
        bad_origin = call(port, "POST", "/api/approve", "{}", {
            "X-Panel-Token": token, "Origin": "http://evil.example",
        })
        missing_project = call(port, "POST", "/api/approve", "{}", {
            "X-Panel-Token": token, "Origin": f"http://127.0.0.1:{port}",
        })
        valid_shape = call(port, "POST", "/api/approve",
                           json.dumps({"project": "missing", "kind": "plan"}), {
                               "X-Panel-Token": token,
                               "Origin": f"http://127.0.0.1:{port}",
                               "Content-Type": "application/json",
                           })
        record = {
            "ok": (projects["status"] == 200 and no_token["status"] == 401
                   and bad_origin["status"] == 401 and missing_project["status"] == 400
                   and valid_shape["status"] == 400),
            "projects": {"status": projects["status"]},
            "without_token": no_token,
            "bad_origin": bad_origin,
            "missing_project": missing_project,
            "unknown_project": valid_shape,
        }
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
        os.environ.pop("SUPERVISOR_PANEL_TOKEN", None)
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(record, ensure_ascii=False, indent=2)[:8000])
    return 0 if record["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
