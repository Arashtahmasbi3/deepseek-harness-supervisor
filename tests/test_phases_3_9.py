"""Phase 3-9 focused contract tests (no network model calls)."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from supervisor import executor, projects_api, sandbox  # noqa: E402
from supervisor.agent_session import SessionManager  # noqa: E402
from supervisor.plan import Step  # noqa: E402
from supervisor.release import ReleaseManager, ReleaseError  # noqa: E402
from supervisor.settings import Project  # noqa: E402


def make_project(root: Path, config: dict | None = None) -> Project:
    base = root / "projects" / "p"
    (base / "workspace").mkdir(parents=True, exist_ok=True)
    (base / "state").mkdir(exist_ok=True)
    cfg = {
        "executor": {"mode": "dsh", "adapter": "persistent", "dsh_home": str(root / "home")},
        "judge": {"enabled": False}, "git": {"enabled": False},
        "correction": {"enabled": True}, "tests": {"enabled": False},
    }
    cfg.update(config or {})
    (base / "config.json").write_text(json.dumps(cfg), encoding="utf-8")
    (base / "goal.md").write_text("# goal\n", encoding="utf-8")
    (base / "plan.json").write_text(json.dumps({"steps": []}), encoding="utf-8")
    return Project("p", root=root)


class TestExecutorAndEvents(unittest.TestCase):
    def test_persistent_adapter_is_selected(self):
        root = Path(tempfile.mkdtemp(prefix="p3-"))
        project = make_project(root)
        step = Step.from_dict({"id": "s1", "title": "t", "instruction": "i",
                               "acceptance": [], "checks": []}, 0)
        with mock.patch.object(executor, "agent_exec", return_value=executor.ExecResult(True, 0, "ok")) as call:
            result = executor.run(project, step, project.workspace, 1)
        self.assertTrue(result.ok)
        call.assert_called_once()

    def test_agent_events_are_mirrored_to_state_ledger(self):
        root = Path(tempfile.mkdtemp(prefix="p4-"))
        project = make_project(root)
        fake = type("Layer", (), {
            "dispatch": lambda self, *a, **k: {
                "ok": True, "final": "done", "session_id": "s-1",
                "events": [{"type": "turn/start"}, {"type": "assistant/message"}],
                "producer": "dsh", "task_id": "s1", "usage": {},
            },
            "close": lambda self, sid: None,
        })()
        with mock.patch("supervisor.agent_comm.AgentCommunicationLayer", return_value=fake), \
             mock.patch("supervisor.intake.load", return_value={"id": "m"}):
            result = executor.agent_exec(project, "do it", timeout=5, task_id="s1")
        self.assertTrue(result.ok)
        lines = (project.state_dir / "events.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 2)
        self.assertEqual(json.loads(lines[0])["session_id"], "s-1")


class TestSessionRegistry(unittest.TestCase):
    def test_resume_mismatch_is_rejected(self):
        root = Path(tempfile.mkdtemp(prefix="p3s-"))
        sessions = SessionManager(root / "sessions.json")
        record = sessions.create("m", "t", "dsh", root / "ws",
                                  dsh_home=str(root / "home"), profile="sdk")
        ok, reason = sessions.validate_resume(record["session_id"],
                                              workspace=root / "other",
                                              dsh_home=str(root / "home"), profile="sdk")
        self.assertFalse(ok)
        self.assertIn("workspace mismatch", reason)
        ok, _ = sessions.validate_resume(record["session_id"], workspace=root / "ws",
                                         dsh_home=str(root / "home"), profile="sdk")
        self.assertTrue(ok)


class TestSandboxFailClosed(unittest.TestCase):
    def test_missing_docker_refuses_fallback(self):
        with mock.patch.object(sandbox.shutil, "which", return_value=None), \
             mock.patch.dict(os.environ, {"SUPERVISOR_SANDBOX": "docker"}):
            result = sandbox._run_docker("echo ok", Path(tempfile.mkdtemp()), 5, None)
        self.assertEqual(result.returncode, -127)
        self.assertIn("refusing to weaken", result.stderr)
        self.assertNotIn("fell back", result.stderr)


class TestControlAndRelease(unittest.TestCase):
    def test_attempt_evidence_package(self):
        from supervisor.runner import Supervisor
        root = Path(tempfile.mkdtemp(prefix="p7-"))
        project = make_project(root)
        obj = object.__new__(Supervisor)
        obj.project = project
        obj.store = type("Store", (), {"log": lambda self, *a, **k: None})()
        result = executor.ExecResult(True, 0, "ok", 1.0, "script", "cmd")
        obj._write_evidence(Step.from_dict({"id": "s1", "title": "t", "instruction": "i",
                                            "acceptance": [], "checks": []}, 0),
                            "a-1", result, [{"name": "x", "ok": True}], ["a.py"], "diff")
        target = project.state_dir / "evidence" / "s1" / "a-1"
        self.assertTrue((target / "result.json").is_file())
        self.assertTrue((target / "checks.json").is_file())
        self.assertTrue((target / "diff.txt").is_file())

    def test_project_control_fields(self):
        root = Path(tempfile.mkdtemp(prefix="p9-"))
        project = make_project(root)
        (project.state_dir / "events.jsonl").write_text('{"x":1}\n{"x":2}\n', encoding="utf-8")
        (project.state_dir / "evidence" / "s1" / "a-1").mkdir(parents=True)
        (project.state_dir / "state.json").write_text(json.dumps({
            "phase": "blocked",
            "steps": {"s1": {"status": "blocked", "blocked_reason": "needs human"}},
        }), encoding="utf-8")
        view = projects_api.project_view("p", root=root)
        self.assertEqual(view["control"]["events"], 2)
        self.assertEqual(view["control"]["evidence_attempts"], 1)
        self.assertTrue(view["control"]["needs_human"])

    def test_publish_requires_exact_commit(self):
        root = Path(tempfile.mkdtemp(prefix="p8-"))
        project = make_project(root)
        manager = ReleaseManager(project)
        with self.assertRaises(ReleaseError):
            manager.publish_check("abc", approved=False)
        with self.assertRaises(ReleaseError):
            manager.publish_check("abc", approved=True, approved_commit="def")


class TestPanelApprovalAuth(unittest.TestCase):
    def test_authorization_rejects_missing_token_or_bad_origin(self):
        from supervisor import ollama_panel
        handler = object.__new__(ollama_panel.Handler)
        with mock.patch.dict(os.environ, {"SUPERVISOR_PANEL_TOKEN": "expected"}, clear=False):
            handler.headers = {"Host": "127.0.0.1:8771"}
            self.assertFalse(handler._authorized())
            handler.headers = {"Host": "127.0.0.1:8771", "X-Panel-Token": "wrong"}
            self.assertFalse(handler._authorized())
            handler.headers = {
                "Host": "127.0.0.1:8771", "X-Panel-Token": "expected",
                "Origin": "http://evil.example",
            }
            self.assertFalse(handler._authorized())
            handler.headers = {
                "Host": "127.0.0.1:8771", "X-Panel-Token": "expected",
                "Origin": "http://127.0.0.1:8771",
            }
            self.assertTrue(handler._authorized())
            handler.headers = {"Host": "evil.example", "X-Panel-Token": "expected"}
            self.assertFalse(handler._authorized())


if __name__ == "__main__":
    unittest.main(verbosity=2)
