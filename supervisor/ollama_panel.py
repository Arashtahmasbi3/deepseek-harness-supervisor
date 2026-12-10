"""Live activity panel for the Ollama judge.

Serves a self-refreshing page at http://127.0.0.1:<port> that shows, in real
time, every judge call the supervisor makes: verdict, confidence, latency and a
Persian reason. Start it with `python -m supervisor panel` (or `panel.cmd`).
"""

from __future__ import annotations

import json
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import activity, projects_api
from .telemetry import TELEMETRY

LIVE_PAGE = Path(__file__).with_name("live.html")
FONT_DIR = Path(__file__).resolve().parents[1] / "docs" / "fonts"
FONT_NAMES = {
    "Vazirmatn-400.woff2",
    "Vazirmatn-700.woff2",
    "Vazirmatn-Latin-400.woff2",
}

PAGE = """<!doctype html>
<html lang="fa" dir="rtl"><head><meta charset="utf-8">
<meta http-equiv="refresh" content="20">
<title>ناظر اولاما — فعالیت زنده</title>
<style>
  body{font-family:Vazirmatn,Tahoma,Arial;background:#0e1420;color:#e7ecf3;margin:0;padding:24px;max-width:960px;margin:0 auto}
  h1{font-size:20px;margin:0 0 4px}
  .sub{color:#8a93a5;font-size:13px;margin-bottom:20px}
  #dot{display:inline-block;width:12px;height:12px;border-radius:50%;background:#3d4657;margin-left:8px;vertical-align:middle}
  .working #dot{background:#34d399;box-shadow:0 0 10px #34d399}
  #indicator{font-weight:bold;font-size:16px}
  .cards{display:flex;gap:12px;margin:18px 0}
  .card{flex:1;background:#141c2b;border:1px solid #223047;border-radius:10px;padding:14px}
  .card .n{font-size:26px;font-weight:bold}
  .card .l{color:#8a93a5;font-size:12px;margin-top:4px}
  table{width:100%;border-collapse:collapse;font-size:13px}
  th,td{text-align:right;padding:8px 10px;border-bottom:1px solid #223047}
  th{color:#8a93a5;font-weight:normal;font-size:12px}
  .pass{color:#34d399}.fail{color:#f87171}.err{color:#fbbf24}.ok{color:#34d399}
  .reason{color:#c3ccda;max-width:360px}
  #foot{color:#5a6478;font-size:11px;margin-top:16px}
</style></head><body>
<h1>ناظر اولاما <span class="sub">— فعالیت زندهٔ داور محلی</span></h1>
<div style="margin:0 0 14px"><a href="/live" style="color:#2dd4bf;text-decoration:none;font-size:13px">داشبورد زنده — EEG / ECG / Task Manager ←</a></div>
<div id="indicator"><span id="dot"></span><span id="state">در حال اتصال…</span></div>
<div class="cards">
  <div class="card"><div class="n ok" id="c-pass">0</div><div class="l">قبول</div></div>
  <div class="card"><div class="n fail" id="c-fail">0</div><div class="l">رد</div></div>
  <div class="card"><div class="n err" id="c-err">0</div><div class="l">خطا</div></div>
  <div class="card"><div class="n" id="c-total">0</div><div class="l">کل فراخوانی‌ها</div></div>
</div>
<table id="feed"><thead><tr><th>زمان</th><th>نوع</th><th>مدل</th><th>نتیجه</th><th>اطمینان</th><th>زمان (s)</th><th>جزئیات</th></tr></thead>
<tbody></tbody></table>
<div id="foot">هر ۲ ثانیه به‌روز می‌شود. فایل لاگ: logs/ollama-activity.jsonl</div>
<script>
async function refresh(){
  try{
    const s = await (await fetch('/status')).json();
    const a = await (await fetch('/activity')).json();
    const working = s.working === true;
    document.body.classList.toggle('working', working);
    document.getElementById('state').textContent = working
      ? ('اولاما در حال کار است — ' + (s.kind||'') + ' با ' + (s.model||''))
      : ('آماده — آخرین فعالیت ' + ((s.last && s.last.ts) ? s.last.ts : '—'));
    const rows = a.slice().reverse();
    document.getElementById('c-pass').textContent = a.filter(e=>e.verdict==='pass').length;
    document.getElementById('c-fail').textContent = a.filter(e=>e.verdict==='fail').length;
    document.getElementById('c-err').textContent = a.filter(e=>e.verdict==='error' || e.ok===false).length;
    document.getElementById('c-total').textContent = a.length;
    const tb = document.querySelector('#feed tbody');
    tb.innerHTML = rows.map(e=>{
      const cls = e.verdict==='pass'?'pass':(e.verdict==='fail'?'fail':'err');
      return `<tr><td>${e.ts||''}</td><td>${e.kind||''}</td><td>${e.model||''}</td>
        <td class="${cls}">${e.verdict||''}</td><td>${e.confidence??''}</td><td>${e.latency_s??''}</td>
        <td class="reason">${(e.detail||'').replace(/</g,'&lt;')}</td></tr>`;
    }).join('');
  }catch(err){ document.getElementById('state').textContent = 'خطا در اتصال به پنل'; }
}
refresh();
setInterval(refresh, 2000);
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def handle_one_request(self):
        try:
            super().handle_one_request()
        except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
            self.close_connection = True

    def _json(self, obj, status: int = 200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _page(self):
        body = PAGE.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _live_page(self):
        try:
            body = LIVE_PAGE.read_bytes()
        except OSError as exc:
            self.send_error(500, f"live page missing: {exc}")
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body)

    def _font(self, name: str):
        if name not in FONT_NAMES:
            self.send_error(404, "font not found")
            return
        path = FONT_DIR / name
        try:
            body = path.read_bytes()
        except OSError:
            self.send_error(404, "font not found")
            return
        self.send_response(200)
        self.send_header("Content-Type", "font/woff2")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "public, max-age=31536000, immutable")
        self.end_headers()
        self.wfile.write(body)

    def _stream(self, project_name: str):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()
        try:
            while True:
                try:
                    project = projects_api.get_project(project_name) if project_name else None
                    payload = json.dumps(TELEMETRY.snapshot(project=project), ensure_ascii=False)
                except Exception as exc:  # noqa: BLE001 - keep the stream alive
                    payload = json.dumps({"error": str(exc)}, ensure_ascii=False)
                self.wfile.write(f"data: {payload}\n\n".encode("utf-8"))
                self.wfile.flush()
                time.sleep(1.0)
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError, OSError):
            return

    def do_GET(self):
        path = self.path.split("?")[0]
        query = parse_qs(urlparse(self.path).query)
        read_paths = {"/activity", "/status", "/api/projects", "/api/live", "/api/live/stream"}
        if path in read_paths and not self._read_authorized(query):
            self._json({"error": "unauthorized"}, status=401)
            return
        project_name = (query.get("project") or [""])[0]
        project = projects_api.get_project(project_name) if project_name else None
        if path == "/activity":
            self._json(activity.recent(60))
        elif path == "/status":
            self._json(activity.status())
        elif path == "/api/projects":
            self._json(projects_api.payload())
        elif path in {"/live", "/live/"}:
            self._live_page()
        elif path.startswith("/fonts/"):
            self._font(path.rsplit("/", 1)[-1])
        elif path == "/api/live":
            try:
                seconds = int(query.get("seconds", ["120"])[0])
            except (TypeError, ValueError):
                seconds = 120
            snap = TELEMETRY.snapshot(project=project)
            if seconds != 120:
                snap = dict(snap)
                snap["series"] = TELEMETRY.history(
                    seconds, project=(project or {}).get("id") if project else None
                )
            self._json(snap)
        elif path == "/api/live/stream":
            self._stream(project_name)
        else:
            self._page()

    def do_POST(self):
        path = self.path.split("?")[0]
        if path != "/api/approve":
            self._json({"error": "not found"}, status=404)
            return
        if not self._authorized():
            self._json({"error": "unauthorized"}, status=401)
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
            payload = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
        except (ValueError, OSError):
            self._json({"error": "invalid json"}, status=400)
            return
        from . import intake
        kind = str(payload.get("kind") or "plan")
        project = str(payload.get("project") or "")
        if not project:
            self._json({"error": "project required"}, status=400)
            return
        try:
            if kind == "goal":
                mission = intake.approve_goal(project)
            elif kind == "plan":
                mission = intake.approve_plan(project)
            else:
                self._json({"error": "kind must be goal or plan"}, status=400)
                return
        except (ValueError, OSError, SystemExit) as exc:
            self._json({"error": str(exc)}, status=400)
            return
        self._json({"ok": True, "project": project, "kind": kind,
                    "mission": intake.summary(mission)})

    def _read_authorized(self, query: dict | None = None) -> bool:
        expected = os.environ.get("SUPERVISOR_PANEL_READ_TOKEN") or ""
        if not expected:
            return True
        query = query or {}
        supplied = self.headers.get("X-Panel-Token") or (query.get("token") or [""])[0]
        host = (self.headers.get("Host") or "").split(":")[0].strip("[]")
        return bool(supplied) and supplied == expected and host in {"127.0.0.1", "localhost", "::1"}

    def _authorized(self) -> bool:
        expected = os.environ.get("SUPERVISOR_PANEL_TOKEN") or ""
        supplied = self.headers.get("X-Panel-Token") or ""
        if not expected or not supplied or supplied != expected:
            return False
        host = (self.headers.get("Host") or "").split(":")[0].strip("[]")
        if host not in {"127.0.0.1", "localhost", "::1"}:
            return False
        origin = self.headers.get("Origin") or ""
        if origin:
            hostname = urlparse(origin).hostname or ""
            if hostname not in {"127.0.0.1", "localhost", "::1"}:
                return False
        return True

    def log_message(self, *args):
        pass  # keep the console quiet


def serve(port: int = 8771) -> int:
    TELEMETRY.enable_history()
    TELEMETRY.start_sampler()
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    url = f"http://127.0.0.1:{port}/"
    print(f"[panel] Ollama activity panel: {url}")
    print("[panel] keep this window open; closing it stops the panel")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8771
    raise SystemExit(serve(port))
