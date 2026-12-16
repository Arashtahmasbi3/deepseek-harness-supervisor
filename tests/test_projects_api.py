"""Dashboard/state API tests: every session must belong to a project."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from supervisor import intake, ollama_panel, projects_api  # noqa: E402


def _zstd(home: Path, session: str, lines: list[dict]) -> None:
    session_dir = home / "sessions" / "--workspace--" / session
    session_dir.mkdir(parents=True, exist_ok=True)
    raw = session_dir / "session.jsonl"
    raw.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in lines) + "\n", encoding="utf-8")
    out = session_dir / "session.v4.jsonl.zstd"
    subprocess.run(
        ["node", str(ROOT / "tests" / "fixture_zstd.js"), str(raw), str(out)],
        check=True,
        capture_output=True,
        text=True,
    )


def _usage_message(seq, total):
    return {
        "type": "assistant/message",
        "seq": seq,
        "data": {
            "turn": 1,
            "step": 1,
            "usage": {"inputTokens": total, "outputTokens": 0, "cacheReadTokens": 0,
                      "cacheWriteTokens": 0, "totalTokens": total},
        },
    }


def make_project(base: Path, name: str, home: Path, session: str, total: int, state_total: int | None = None):
    proj = base / "projects" / name
    (proj / "state").mkdir(parents=True)
    (proj / "workspace").mkdir()
    (proj / "config.json").write_text(
        json.dumps(
            {
                "goal_file": "goal.md",
                "plan_file": "plan.json",
                "workspace": "workspace",
                "state_dir": "state",
                "executor": {"mode": "dsh", "dsh_home": str(home), "session_mode": "per_project"},
                "judge": {"enabled": True, "model": "qwen3:4b", "mode": "advisor"},
                "git": {"enabled": False},
            }
        ),
        encoding="utf-8",
    )
    (proj / "goal.md").write_text("# goal\n", encoding="utf-8")
    (proj / "plan.json").write_text(json.dumps({"steps": []}), encoding="utf-8")
    state = {
        "project": name,
        "phase": "running",
        "message": "",
        "updated_at": "2026-12-09T01:00:00+03:30",
        "current": "s1",
        "dsh_session": session,
        "steps": {
            "s1": {
                "id": "s1",
                "title": "step",
                "status": "unreviewed",
                "attempts": 1,
                "producer_attempts": 1,
                "review_attempts": 0,
                "review_pending": True,
                "last_attempt": {"attempt_id": "a1", "producer_ok": True, "checks": []},
            }
        },
        "stats": {
            "executor_calls": 1,
            "judge_calls": 0,
            "blocked_events": 0,
            "input_tokens": state_total if state_total is not None else total,
            "output_tokens": 0,
            "cache_tokens": 0,
            "total_tokens": state_total if state_total is not None else total,
        },
        "last_judge": {"ts": "2026-12-09T00:59:00+03:30", "verdict": "pass", "model": "qwen3:4b"},
    }
    (proj / "state" / "state.json").write_text(json.dumps(state), encoding="utf-8")


class TestProjectViews(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="projects-api-"))
        self.home = self.tmp / "dsh-home"
        _zstd(self.home, "s1", [{"type": "session", "sessionId": "s1"}, _usage_message(1, 110)])
        _zstd(self.home, "s2", [{"type": "session", "sessionId": "s2"}, _usage_message(1, 220)])
        make_project(self.tmp, "p1", self.home, "s1", 110)
        make_project(self.tmp, "p2", self.home, "s2", 220, state_total=999)
        # A project with no session must not borrow another project's numbers.
        make_project(self.tmp, "p3", self.home, "", 0, state_total=0)

    def test_each_project_uses_its_own_session(self):
        p1 = projects_api.project_view("p1", root=self.tmp)
        p2 = projects_api.project_view("p2", root=self.tmp)
        self.assertEqual(p1["session"]["id"], "s1")
        self.assertEqual(p1["session"]["tokens"]["total"], 110)
        self.assertEqual(p2["session"]["id"], "s2")
        self.assertEqual(p2["session"]["tokens"]["total"], 220)
        self.assertEqual(p2["session"]["tokens"]["total"], 220, "must not pick newest s2 for p1")

    def test_producer_and_judge_are_separate(self):
        p1 = projects_api.project_view("p1", root=self.tmp)
        self.assertEqual(p1["producer"]["status"], "waiting_review")
        self.assertTrue(p1["producer"]["review_pending"])
        self.assertEqual(p1["judge"]["status"], "idle")
        self.assertEqual(p1["judge"]["model"], "qwen3:4b")

    def test_no_session_is_unknown_not_zero(self):
        p3 = projects_api.project_view("p3", root=self.tmp)
        self.assertFalse(p3["session"]["available"])
        self.assertIsNone(p3["session"]["tokens"])
        self.assertEqual(p3["state_token_source"], "unknown")
        self.assertIsNone(p3["token_delta"])

    def test_legacy_state_token_mismatch_is_reported(self):
        p2 = projects_api.project_view("p2", root=self.tmp)
        self.assertEqual(p2["state_token_source"], "legacy-unverified")
        self.assertTrue(any("token mismatch" in error for error in p2["errors"]))

    def test_busy_and_owner_are_exposed(self):
        from supervisor.locks import ProjectLockManager

        project = type("P", (), {"name": "p1", "dir": self.tmp / "projects" / "p1"})()
        manager = ProjectLockManager(root=self.tmp)
        handle = manager.acquire(project, mode="run", run_id="test-run")
        try:
            view = projects_api.project_view("p1", root=self.tmp)
            self.assertTrue(view["busy"])
            self.assertTrue(view["owner"])
            self.assertEqual(view["owner"].get("mode"), "run")
        finally:
            handle.release()

    def test_approved_plan_without_state_has_explicit_phase(self):
        created = intake.create(
            "Create a small calculator with tests.", project="planonly", root=self.tmp
        )
        project = created["project"]
        intake.approve_goal("planonly", root=self.tmp)
        intake.register_plan(project, {"steps": [{"id": "s1", "title": "work"}]})
        intake.approve_plan("planonly", root=self.tmp)
        view = projects_api.project_view("planonly", root=self.tmp)
        self.assertEqual(view["phase"], "plan_approved")
        self.assertIn("run has not started", view["message"])
        self.assertIn("no execution state yet", view["errors"])

    def test_stale_blocked_state_is_refreshed_after_plan_approval(self):
        created = intake.create(
            "Create a small calculator with tests.", project="stalephase", root=self.tmp
        )
        project = created["project"]
        intake.approve_goal("stalephase", root=self.tmp)
        intake.register_plan(project, {"steps": [{"id": "s1", "title": "work"}]})
        intake.approve_plan("stalephase", root=self.tmp)
        project.state_dir.mkdir(parents=True, exist_ok=True)
        (project.state_dir / "state.json").write_text(
            json.dumps({
                "phase": "blocked",
                "message": "plan not approved: run `python -m supervisor approve --plan`",
                "steps": {},
            }),
            encoding="utf-8",
        )
        view = projects_api.project_view("stalephase", root=self.tmp)
        self.assertEqual(view["phase"], "plan_approved")
        self.assertIn("run has not started", view["message"])

    def test_manual_plan_without_state_is_explicit(self):
        make_project(self.tmp, "manual", self.home, "", 0)
        (self.tmp / "projects" / "manual" / "state" / "state.json").unlink()
        view = projects_api.project_view("manual", root=self.tmp)
        self.assertEqual(view["phase"], "not_started")
        self.assertIn("No registered Plan", view["message"])
        self.assertIn("no execution state yet", view["errors"])

    def test_payload_lists_all_projects(self):
        data = projects_api.payload(root=self.tmp)
        names = {p["id"] for p in data["projects"]}
        self.assertEqual(names, {"p1", "p2", "p3"})
        self.assertEqual(data["errors"], [])


class TestLiveBinding(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="live-binding-"))
        cls.home = cls.tmp / "dsh-home"
        _zstd(cls.home, "s1", [{"type": "session", "sessionId": "s1"}, _usage_message(1, 110)])
        _zstd(cls.home, "s2", [{"type": "session", "sessionId": "s2"}, _usage_message(1, 220)])
        make_project(cls.tmp, "p1", cls.home, "s1", 110)
        make_project(cls.tmp, "p2", cls.home, "s2", 220)
        cls.old_root = projects_api.ROOT
        projects_api.ROOT = cls.tmp
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), ollama_panel.Handler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        projects_api.ROOT = cls.old_root

    def get(self, path):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}", timeout=10) as response:
            return response.status, response.read().decode("utf-8")

    def test_projects_endpoint(self):
        status, body = self.get("/api/projects")
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertEqual({p["id"] for p in data["projects"]}, {"p1", "p2"})
        self.assertEqual(data["projects"][0]["session"]["tokens"]["total"] in (110, 220), True)

    def test_live_without_project_has_no_linked_session(self):
        seen = {}
        def fake_snapshot(force=False, project=None):
            seen["project"] = project
            return {"project": project, "series": {"t": []}, "ollama": {}, "deepseek": {}}
        with mock.patch.object(ollama_panel.TELEMETRY, "snapshot", side_effect=fake_snapshot):
            status, _ = self.get("/api/live")
        self.assertEqual(status, 200)
        self.assertIsNone(seen.get("project"))

    def test_live_with_project_passes_the_selected_project(self):
        seen = {}
        def fake_snapshot(force=False, project=None):
            seen["project"] = project
            return {"project": project, "series": {"t": []}, "ollama": {}, "deepseek": {}}
        with mock.patch.object(ollama_panel.TELEMETRY, "snapshot", side_effect=fake_snapshot):
            status, _ = self.get("/api/live?project=p1")
        self.assertEqual(status, 200)
        self.assertEqual(seen["project"]["id"], "p1")
        self.assertEqual(seen["project"]["session"]["id"], "s1")


if __name__ == "__main__":
    unittest.main(verbosity=2)
