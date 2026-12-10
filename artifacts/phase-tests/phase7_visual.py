"""Real Phase 7 proof: Playwright detects a deliberate visual regression."""
from __future__ import annotations

import json
import sys
import tempfile
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from supervisor.plan import Step  # noqa: E402
from supervisor.settings import Project  # noqa: E402
from supervisor.test_orchestrator import TestOrchestrator  # noqa: E402

OUT = ROOT / "artifacts" / "phase-tests" / "phase7-visual.json"


def main() -> int:
    base = Path(tempfile.mkdtemp(prefix="phase7-visual-"))
    site = base / "site"
    site.mkdir()
    index = site / "index.html"
    index.write_text(
        "<!doctype html><html><body style='margin:0;background:#fff'>"
        "<div style='width:320px;height:200px;background:#ff0000'></div></body></html>",
        encoding="utf-8",
    )
    project_dir = base / "projects" / "project"
    (project_dir / "workspace").mkdir(parents=True)
    (project_dir / "state").mkdir()
    (project_dir / "config.json").write_text(json.dumps({
        "executor": {"mode": "script"}, "judge": {"enabled": False},
        "git": {"enabled": False},
        "tests": {
            "enabled": True,
            "browser": {"url": "", "name": "phase7", "video": False,
                        "viewport": {"width": 800, "height": 600}},
            "commands": {},
        },
    }), encoding="utf-8")
    (project_dir / "goal.md").write_text("# visual\n", encoding="utf-8")
    (project_dir / "plan.json").write_text(json.dumps({"steps": []}), encoding="utf-8")

    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(site), **kwargs)
        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    try:
        project = Project("project", root=base)
        cfg = json.loads((project_dir / "config.json").read_text(encoding="utf-8"))
        cfg["tests"]["browser"]["url"] = f"http://127.0.0.1:{port}/index.html"
        (project_dir / "config.json").write_text(json.dumps(cfg), encoding="utf-8")
        project = Project("project", root=base)
        step = Step.from_dict({"id": "ui", "title": "UI", "instruction": "ui",
                               "acceptance": ["visual"], "checks": [],
                               "required_tests": ["browser", "visual"],
                               "aspects": ["ui"]}, 0)
        orchestrator = TestOrchestrator(project, step)
        first = orchestrator.run(files=None, regression=False, suites=["browser", "visual"])
        index.write_text(
            "<!doctype html><html><body style='margin:0;background:#fff'>"
            "<div style='width:320px;height:200px;background:#0000ff'></div></body></html>",
            encoding="utf-8",
        )
        second = orchestrator.run(files=None, regression=False, suites=["browser", "visual"])
        visual = next((r for r in second.get("results") or [] if r.get("suite") == "visual"), {})
        record = {
            "ok": visual.get("status") == "fail",
            "first_visual": next((r for r in first.get("results") or [] if r.get("suite") == "visual"), {}),
            "second_visual": visual,
            "first_ok": first.get("ok"),
            "second_ok": second.get("ok"),
            "run_dirs": [first.get("run_dir"), second.get("run_dir")],
            "url": f"http://127.0.0.1:{port}/index.html",
        }
    finally:
        server.shutdown()
        server.server_close()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(record, ensure_ascii=False, indent=2)[:8000])
    return 0 if record["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
