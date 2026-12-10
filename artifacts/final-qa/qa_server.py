"""Isolated QA server for FINAL-QA.

It never reads or writes production project state:

* root = artifacts/final-qa/isolated-root
* synthetic projects are created below it
* Telemetry is in-memory only (persist=False)
* activity/log roots are redirected below the isolated root
* the production repository is only read for the static HTML/fonts.
"""
from __future__ import annotations

import json
import shutil
import sys
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE / "isolated-root"
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO))

# Redirect every stateful path before importing the panel/project view modules.
import supervisor.settings as settings  # noqa: E402
settings.ROOT = ROOT

import supervisor.projects_api as projects_api  # noqa: E402
projects_api.ROOT = ROOT

import supervisor.activity as activity  # noqa: E402
activity.LOGS = ROOT / "logs"
activity.ACTIVITY = activity.LOGS / "ollama-activity.jsonl"
activity.STATUS = activity.LOGS / "ollama-status.json"

from supervisor.telemetry import Telemetry  # noqa: E402
import supervisor.ollama_panel as panel  # noqa: E402

telemetry = Telemetry(log_path=ROOT / "logs" / "server.log", persist=False)
telemetry.history_db = None
telemetry.enable_history = lambda: None  # type: ignore[method-assign]
telemetry.start_sampler = lambda interval=1.0: None  # type: ignore[method-assign]
panel.TELEMETRY = telemetry

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8773


def _write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def _project(name: str, phase: str, *, total: int, passed: int,
             current: str, message: str, steps: list[dict]) -> None:
    base = ROOT / "projects" / name
    if base.exists():
        shutil.rmtree(base)
    (base / "workspace").mkdir(parents=True)
    (base / "state").mkdir(parents=True)
    _write_json(base / "config.json", {
        "goal_file": "goal.md", "plan_file": "plan.json",
        "workspace": "workspace", "state_dir": "state",
        "executor": {"mode": "script", "timeout_s": 30},
        "judge": {"enabled": False},
        "git": {"enabled": False},
        "limits": {"max_attempts_per_step": 2},
    })
    (base / "goal.md").write_text(f"# Synthetic QA project {name}\n\n## هدف\nQA fixture only.\n", encoding="utf-8")
    _write_json(base / "plan.json", {"steps": [
        {"id": s["id"], "title": s["title"], "instruction": s["instruction"],
         "acceptance": s["acceptance"], "checks": [],
         "file_scope": [], "phase": "p1"}
        for s in steps
    ]})
    (base / "workspace" / "README.md").write_text(f"# {name}\n", encoding="utf-8")
    counts = {"total": len(steps), "passed": passed, "failed": 0, "blocked": 0,
              "pending": len(steps) - passed, "running": 0, "unreviewed": 0}
    _write_json(base / "state" / "state.json", {
        "project": name, "goal": "synthetic QA fixture",
        "phase": phase, "message": message,
        "created_at": "2026-12-09T05:00:00+03:30",
        "updated_at": "2026-12-09T05:30:00+03:30",
        "current": current,
        "steps": {
            s["id"]: {
                "id": s["id"], "title": s["title"], "status": s["status"],
                "attempts": 1 if s["status"] != "pending" else 0,
                "producer_attempts": 1 if s["status"] != "pending" else 0,
                "review_attempts": 1 if s["status"] == "passed" else 0,
                "verdict": "pass" if s["status"] == "passed" else None,
                "confidence": 0.9 if s["status"] == "passed" else None,
                "gaps": [], "checks": [], "files": [], "diff": "",
                "commit": "abc1234" if s["status"] == "passed" else None,
                "updated_at": "2026-12-09T05:30:00+03:30",
                "finished_at": "2026-12-09T05:30:00+03:30" if s["status"] in {"passed", "failed"} else None,
            } for s in steps
        },
        "stats": {"total_tokens": total, "input_tokens": max(1, total // 8),
                  "output_tokens": max(1, total // 20), "cache_tokens": max(0, total // 2),
                  "token_source": "dsh-session-incremental",
                  "executor_calls": 2, "judge_calls": 1, "blocked_events": 0},
        "counts": counts,
        "busy": None,
        "review_pending": False,
        "last_attempt": {"id": "a-qa1", "files": [], "diff": "", "checks": []},
    })


def seed() -> None:
    LOGS = ROOT / "logs"
    if LOGS.exists():
        shutil.rmtree(LOGS)
    LOGS.mkdir(parents=True)
    (LOGS / "ollama-activity.jsonl").write_text("", encoding="utf-8")
    _write_json(LOGS / "ollama-status.json", {"working": False, "last": None,
                                              "updated_at": time.time()})
    _project("qa-alpha", "done", total=77126, passed=2, current=None,
             message="همهٔ مراحل تأیید شدند",
             steps=[
                 {"id": "s1", "title": "ساخت قالب", "status": "passed",
                  "instruction": "قالب را بساز", "acceptance": ["قالب موجود است"]},
                 {"id": "s2", "title": "تست قالب", "status": "passed",
                  "instruction": "تست را اجرا کن", "acceptance": ["تست قبول"]},
             ])
    _project("qa-beta", "blocked", total=10629, passed=1, current="s2",
             message="منتظر تصمیم انسان",
             steps=[
                 {"id": "s1", "title": "API اولیه", "status": "passed",
                  "instruction": "API را بساز", "acceptance": ["endpoint موجود"]},
                 {"id": "s2", "title": "API احراز هویت", "status": "blocked",
                  "instruction": "auth را اضافه کن", "acceptance": ["login تست شود"]},
             ])


def main() -> None:
    seed()
    server = ThreadingHTTPServer(("127.0.0.1", PORT), panel.Handler)
    print(f"[qa] isolated root: {ROOT}")
    print(f"[qa] server: http://127.0.0.1:{PORT}/")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
