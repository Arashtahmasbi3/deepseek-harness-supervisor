"""Live activity panel for the Ollama judge.

Serves a self-refreshing page at http://127.0.0.1:<port> that shows, in real
time, every judge call the supervisor makes: verdict, confidence, latency and a
Persian reason. Start it with `python -m supervisor panel` (or `panel.cmd`).
"""

from __future__ import annotations

import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import activity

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
    def _json(self, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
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

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/activity":
            self._json(activity.recent(60))
        elif path == "/status":
            self._json(activity.status())
        else:
            self._page()

    def log_message(self, *args):
        pass  # keep the console quiet


def serve(port: int = 8771) -> int:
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
