"""Functional test: Playwright visual failure -> correction -> same fake session."""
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

from supervisor.agent_adapters import ProducerAdapter  # noqa: E402
from supervisor.agent_comm import AgentCommunicationLayer  # noqa: E402
from supervisor.correction import ClosedLoopCorrector  # noqa: E402
from supervisor.plan import Step  # noqa: E402
from supervisor.settings import Project  # noqa: E402
from supervisor.test_orchestrator import TestOrchestrator  # noqa: E402


class FakeVisualProducer(ProducerAdapter):
    name = "fake-visual"

    def __init__(self, css: Path):
        self.css = css
        self.prompts = []

    def capabilities(self):
        return {"sdk_profile": True, "events": True}

    def start(self, session, workspace):
        return {"ok": True, "session_id": session["session_id"]}

    def send(self, session, text, timeout, on_event=None):
        self.prompts.append(str(text)[:2000])
        self.css.write_text(
            "body{margin:0;background:#fff}"
            "#box{width:320px;height:200px;background:#ff0000}",
            encoding="utf-8",
        )
        return {"ok": True, "session_id": session["session_id"], "final": "restored baseline",
                "events": [{"type": "assistant/message"}], "status": "idle"}

    def resume(self, session, workspace):
        return {"ok": True, "resumed": True}

    def status(self, session):
        return {"status": "idle", "alive": True}


def main() -> int:
    base = Path(tempfile.mkdtemp(prefix="visual-loop-"))
    site = base / "site"; site.mkdir()
    css = site / "style.css"
    css.write_text("body{margin:0;background:#fff}#box{width:320px;height:200px;background:#ff0000}",
                   encoding="utf-8")
    (site / "index.html").write_text(
        "<!doctype html><html><head><link rel='icon' href='data:,'>"
        "<link rel='stylesheet' href='style.css'></head>"
        "<body><div id='box'></div></body></html>", encoding="utf-8")
    project_dir = base / "projects" / "visual"
    (project_dir / "workspace").mkdir(parents=True)
    (project_dir / "state").mkdir()
    (project_dir / "config.json").write_text(json.dumps({
        "executor": {"mode": "script"}, "judge": {"enabled": False},
        "git": {"enabled": False}, "correction": {"enabled": True, "max_attempts": 2},
        "tests": {"enabled": True, "browser": {"url": "", "name": "visual", "video": False,
                                                "viewport": {"width": 800, "height": 600}},
                  "required": ["visual"]},
        "quality": {"require_command_check": False, "judge_high_confidence_veto": False},
    }), encoding="utf-8")
    (project_dir / "goal.md").write_text("# visual\n", encoding="utf-8")
    (project_dir / "plan.json").write_text('{"steps":[]}', encoding="utf-8")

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
        project = Project("visual", root=base)
        cfg = json.loads((project_dir / "config.json").read_text(encoding="utf-8"))
        cfg["tests"]["browser"]["url"] = f"http://127.0.0.1:{port}/index.html"
        (project_dir / "config.json").write_text(json.dumps(cfg), encoding="utf-8")
        project = Project("visual", root=base)
        step = Step.from_dict({"id": "ui", "title": "UI", "instruction": "restore visual baseline",
                               "acceptance": ["baseline"], "checks": [], "required_tests": ["visual"],
                               "file_scope": ["style.css"]}, 0)
        # Real baseline: red box.
        TestOrchestrator(project, step).run(files=None, regression=False, suites=["browser", "visual"])
        # Defect: blue box.
        css.write_text("body{margin:0;background:#fff}#box{width:320px;height:200px;background:#0000ff}",
                       encoding="utf-8")
        fake = FakeVisualProducer(css)
        layer = AgentCommunicationLayer(root=base, adapters=[fake])
        result = ClosedLoopCorrector(
            project, step, layer=layer, producer="fake-visual",
            max_attempts=2, timeout=30,
        ).run()
        record = {
            "ok": bool(result.get("accepted")),
            "accepted": result.get("accepted"),
            "session_id": result.get("session_id"),
            "prompt_contains_visual": any("visual" in p.lower() for p in fake.prompts),
            "prompt_contains_hash": any("50079792" in p for p in fake.prompts),
            "prompts": fake.prompts,
            "result": {k: result.get(k) for k in ("accepted", "reason", "session_id")},
            "revisions": result.get("revisions"),
            "css_after": css.read_text(encoding="utf-8"),
        }
    finally:
        server.shutdown(); server.server_close(); thread.join(timeout=2)
    out = ROOT / "artifacts" / "review2" / "visual-closed-loop.json"
    out.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(record, ensure_ascii=False, indent=2)[:8000])
    return 0 if record["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
