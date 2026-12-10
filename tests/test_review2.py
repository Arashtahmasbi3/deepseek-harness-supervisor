"""Regression tests for the second review (review-2)."""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from supervisor import acceptance, executor, sandbox, security, settings, watch  # noqa: E402
from supervisor.correction import ClosedLoopCorrector, Verifier  # noqa: E402
from supervisor.plan import Step  # noqa: E402
from supervisor.release import ReleaseManager  # noqa: E402
from supervisor.runner import Supervisor  # noqa: E402
from supervisor.settings import Project  # noqa: E402


def make_project(root: Path, config: dict | None = None) -> Project:
    base = root / "projects" / "p"
    (base / "workspace").mkdir(parents=True, exist_ok=True)
    (base / "state").mkdir(exist_ok=True)
    cfg = {
        "executor": {"mode": "dsh"}, "judge": {"enabled": False},
        "git": {"enabled": False}, "tests": {"enabled": False},
        "correction": {"enabled": True},
    }
    cfg.update(config or {})
    (base / "config.json").write_text(json.dumps(cfg), encoding="utf-8")
    (base / "goal.md").write_text("# goal\n", encoding="utf-8")
    (base / "plan.json").write_text(json.dumps({"steps": []}), encoding="utf-8")
    return Project("p", root=root)


class FakeStore:
    def __init__(self, counts=None):
        self.data = {"current": "s1", "stats": {}}
        self.calls = []
        self._counts = counts or {"pending": 0, "running": 0, "failed": 0, "blocked": 0}

    def step(self, _sid):
        return {"producer_attempts": 1, "review_attempts": 0}

    def transition(self, *a, **k):
        self.calls.append(("transition", a, k))

    def record_attempt(self, *a, **k):
        self.calls.append(("record", a, k))

    def log(self, *a, **k):
        self.calls.append(("log", a, k))

    def set_phase(self, *a, **k):
        self.calls.append(("phase", a, k))

    def counts(self):
        return dict(self._counts)

    def save(self):
        self.calls.append(("save", (), {}))


class TestReview2(unittest.TestCase):
    def test_interrupted_step_with_evidence_is_re_reviewed(self):
        root = Path(tempfile.mkdtemp(prefix="r2-interrupt-"))
        project = make_project(root)

        class RecoveryStore:
            def __init__(self):
                self.calls = []
                self.states = {
                    "s1": {"status": "running", "last_attempt": {"attempt_id": "a1",
                                                                  "producer_ok": True,
                                                                  "checks": [{"ok": True}]}},
                    "s2": {"status": "running", "last_attempt": None},
                }

            def step(self, sid):
                return self.states[sid]

            def transition(self, sid, status, **fields):
                self.calls.append((sid, status, fields))

            def log(self, *a, **k):
                pass

        store = RecoveryStore()
        sup = object.__new__(Supervisor)
        sup.project = project
        sup.store = store
        sup.steps = [
            Step.from_dict({"id": "s1", "title": "t", "instruction": "i",
                            "acceptance": [], "checks": []}, 0),
            Step.from_dict({"id": "s2", "title": "t2", "instruction": "i",
                            "acceptance": [], "checks": []}, 1),
        ]
        sup._recover_interrupted()
        self.assertEqual(store.calls[0][1], "unreviewed")
        self.assertEqual(store.calls[1][1], "failed")

    def test_finish_attempt_keeps_check_gaps_without_verdict(self):
        root = Path(tempfile.mkdtemp(prefix="r2-feedback-"))
        project = make_project(root)
        store = FakeStore()
        sup = object.__new__(Supervisor)
        sup.project = project
        sup.store = store
        step = Step.from_dict({"id": "s1", "title": "t", "instruction": "i",
                               "acceptance": [], "checks": []}, 0)
        record = {"checks": [{"name": "command", "ok": False,
                               "detail": "AssertionError: add(2,3) != 5"}]}
        with mock.patch.object(Supervisor, "_record_attempt"):
            sup._finish_attempt(step, record, False, {})
        transition = next(k for call, a, k in store.calls if call == "transition")
        self.assertTrue(any("AssertionError" in gap for gap in transition["gaps"]))
        self.assertIn("AssertionError", transition["reason"])

    def test_corrector_uses_same_store_and_does_not_finish_early(self):
        root = Path(tempfile.mkdtemp(prefix="r2-store-"))
        project = make_project(root)
        store = FakeStore({"pending": 1, "running": 0, "failed": 0, "blocked": 0})
        corrector = object.__new__(ClosedLoopCorrector)
        corrector.project = project
        corrector.step = Step.from_dict({"id": "s1", "title": "t", "instruction": "i",
                                          "acceptance": [], "checks": []}, 0)
        corrector.store = store
        corrector._update_state(accepted=True, escalated=False, reason="ok")
        phases = [a[0] for call, a, k in store.calls if call == "phase"]
        self.assertEqual(phases, ["running"])
        store._counts = {"pending": 0, "running": 0, "failed": 0, "blocked": 0}
        corrector._update_state(accepted=True, escalated=False, reason="ok")
        phases = [a[0] for call, a, k in store.calls if call == "phase"]
        self.assertEqual(phases, ["running", "done"])

    def test_external_acceptance_ignores_workspace_test(self):
        root = Path(tempfile.mkdtemp(prefix="r2-accept-"))
        project = make_project(root)
        (project.workspace / "calc.py").write_text("def add(a,b):\n    return a-b\n", encoding="utf-8")
        (project.workspace / "test_bad.py").write_text(
            "def test_ok():\n    assert True\n", encoding="utf-8"
        )
        external = project.dir / "acceptance" / "tests" / "s1"
        external.mkdir(parents=True)
        (external / "test_add.py").write_text(
            "import unittest\nfrom calc import add\n\n"
            "class TestAdd(unittest.TestCase):\n"
            "    def test_add(self):\n        self.assertEqual(add(2, 3), 5)\n",
            encoding="utf-8",
        )
        step = Step.from_dict({"id": "s1", "title": "t", "instruction": "i",
                               "acceptance": [], "checks": []}, 0)
        acceptance.AcceptanceStore(project).sync([step.public()])
        checks = acceptance.run_checks(project, project.workspace, step)
        external_result = next(item for item in checks if item["name"] == "acceptance-tests")
        self.assertFalse(external_result["ok"])
        (project.workspace / "calc.py").write_text("def add(a,b):\n    return a+b\n", encoding="utf-8")
        checks = acceptance.run_checks(project, project.workspace, step)
        self.assertTrue(next(item for item in checks if item["name"] == "acceptance-tests")["ok"])
        (external / "test_add.py").write_text(
            "import unittest\n\nclass TestAdd(unittest.TestCase):\n"
            "    def test_add(self):\n        self.assertTrue(True)\n",
            encoding="utf-8",
        )
        checks = acceptance.run_checks(project, project.workspace, step)
        self.assertFalse(next(item for item in checks if item["name"] == "acceptance-tests")["ok"])

    def test_persistent_adapter_reuses_saved_session(self):
        root = Path(tempfile.mkdtemp(prefix="r2-session-"))
        project = make_project(root, {"executor": {"mode": "dsh", "adapter": "persistent"}})
        (project.state_dir / "agent-session.txt").write_text("session-old", encoding="utf-8")
        step = Step.from_dict({"id": "s1", "title": "t", "instruction": "i",
                               "acceptance": [], "checks": []}, 0)
        with mock.patch.object(executor, "agent_exec", return_value=executor.ExecResult(True, 0, "ok")) as call:
            executor.run(project, step, project.workspace, 2)
        self.assertEqual(call.call_args.kwargs.get("session_id"), "session-old")

    def test_check_env_has_no_api_key(self):
        clean = security.scrub_env({"PATH": "x", "DEEPSEEK_API_KEY": "secret"})
        self.assertNotIn("DEEPSEEK_API_KEY", clean)
        allowed = security.scrub_env({"PATH": "x", "DEEPSEEK_API_KEY": "secret"}, allow_secret=True)
        self.assertEqual(allowed["DEEPSEEK_API_KEY"], "secret")

    def test_quoted_python_check_preserves_single_quotes(self):
        command = 'python -c "from pathlib import Path; assert Path(\'a.txt\').read_text()==\'A\'"'
        argv = security.validate_command(command)
        self.assertEqual(argv[0], "python")
        self.assertIn("Path('a.txt')", argv[2])
        self.assertTrue(argv[2].endswith("=='A'"))

    def test_git_option_and_shell_are_rejected(self):
        with self.assertRaises(security.CommandDenied):
            security.validate_command("git -C . push")
        with self.assertRaises(security.CommandDenied):
            security.validate_command("python ok.py; rm -rf victim")
        ws = Path(tempfile.mkdtemp(prefix="r2-sandbox-"))
        result = sandbox.run("python ok.py; rm -rf victim", ws, timeout=5)
        self.assertEqual(result.returncode, -126)

    def test_release_requires_step_and_tests(self):
        root = Path(tempfile.mkdtemp(prefix="r2-release-"))
        settings.ROOT = root
        project = make_project(root)
        manager = ReleaseManager(project)
        self.assertFalse(manager.quality_gate(None)["ok"])
        step = Step.from_dict({"id": "s1", "title": "t", "instruction": "i",
                               "acceptance": [], "checks": []}, 0)
        self.assertFalse(manager.quality_gate(step)["ok"])
        from supervisor import __main__ as cli
        args = type("Args", (), {
            "project": "p", "prepare": False, "commit": "msg", "step": "",
            "approve_hash": "", "task": "", "revision": "", "rollback": "",
            "approve": False,
        })()
        self.assertEqual(cli.cmd_release(args), 2)

    def test_ready_signal_is_consumed_after_tick(self):
        root = Path(tempfile.mkdtemp(prefix="r2-ready-"))
        project = make_project(root, {"watch": {"enabled": True, "require_ready": True},
                                      "judge": {"enabled": True, "require_model": False}})
        (project.dir / "plan.json").write_text(json.dumps({"steps": [
            {"id": "s1", "title": "one", "instruction": "do", "acceptance": ["ok"],
             "checks": [{"type": "file_exists", "path": "ok.txt"}],
             "command": "python -c \"print('ok')\""}
        ]}), encoding="utf-8")
        (project.workspace / "ok.txt").write_text("OK", encoding="utf-8")
        (project.state_dir / "READY-FOR-REVIEW").write_text("ready", encoding="utf-8")
        state = {"projects": {}}
        with mock.patch.object(watch.guard, "is_ready", return_value=(True, "ok")), \
             mock.patch.object(watch.loop, "tick", return_value={"step": "s1", "passed": True}), \
             mock.patch.object(watch, "_save_state"):
            watch.observe_project(project, state, settle=0)
            watch.observe_project(project, state, settle=0)
        self.assertFalse((project.state_dir / "READY-FOR-REVIEW").exists())

    def test_quality_defaults_are_safe(self):
        self.assertTrue(settings.DEFAULTS["quality"]["require_command_check"])
        self.assertTrue(settings.DEFAULTS["quality"]["judge_high_confidence_veto"])

    def test_mark_ready_command_creates_signal(self):
        from supervisor import __main__ as cli
        root = Path(tempfile.mkdtemp(prefix="r2-mark-"))
        settings.ROOT = root
        make_project(root)
        code = cli.cmd_mark_ready(type("Args", (), {"project": "p"})())
        self.assertEqual(code, 0)
        self.assertTrue((root / "projects" / "p" / "state" / "READY-FOR-REVIEW").is_file())

    def test_invalid_state_transition_is_rejected(self):
        from supervisor.state import StateTransitionError, Store
        root = Path(tempfile.mkdtemp(prefix="r2-state-"))
        project = make_project(root)
        (project.dir / "plan.json").write_text(json.dumps({"steps": [
            {"id": "s1", "title": "t", "instruction": "i",
             "acceptance": [], "checks": []}
        ]}), encoding="utf-8")
        from supervisor.plan import load_plan
        steps = load_plan(project)[1]
        store = Store(project.state_dir, project.name, project.goal_text(), steps)
        store.transition("s1", "passed", reason="legacy")
        with self.assertRaises(StateTransitionError):
            store.transition("s1", "running", reason="illegal resume")

    def test_visual_failure_becomes_a_correction_issue(self):
        corrector = object.__new__(ClosedLoopCorrector)
        issues = corrector._test_issues({"tests": {"results": [{
            "suite": "visual", "status": "fail",
            "reason": "visual regression: hash differs",
            "expected_hash": "a", "actual_hash": "b",
        }]}})
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0]["category"], "visual")
        self.assertIn("visual regression", issues[0]["detail"])

    def test_token_cap_blocks_next_attempt(self):
        class Store:
            data = {"stats": {"executor_calls": 0, "judge_calls": 0,
                              "blocked_events": 0, "total_tokens": 5}}

        sup = object.__new__(Supervisor)
        sup.store = Store()
        sup.limits = {"max_total_tokens": 1, "max_total_minutes": 120}
        sup.t0 = None
        with mock.patch.object(Supervisor, "_finish") as finish:
            self.assertTrue(sup._over_budget())
        finish.assert_called_once()
        self.assertIn("توکن", finish.call_args.args[1])

    def test_read_api_token_is_enforced(self):
        from supervisor import ollama_panel
        handler = object.__new__(ollama_panel.Handler)
        with mock.patch.dict(os.environ, {"SUPERVISOR_PANEL_READ_TOKEN": "read"}, clear=False):
            handler.headers = {"Host": "127.0.0.1:8771"}
            self.assertFalse(handler._read_authorized({}))
            self.assertFalse(handler._read_authorized({"token": ["bad"]}))
            self.assertTrue(handler._read_authorized({"token": ["read"]}))
            handler.headers = {"Host": "evil.example", "X-Panel-Token": "read"}
            self.assertFalse(handler._read_authorized({}))

    def test_queue_pending_is_real(self):
        from supervisor import projects_api
        root = Path(tempfile.mkdtemp(prefix="r2-queue-"))
        project = make_project(root)
        (project.state_dir / "state.json").write_text(json.dumps({
            "dsh_session": "s1", "steps": {},
        }), encoding="utf-8")
        queue = root / "logs" / "agent-queue.sqlite"
        queue.parent.mkdir(parents=True)
        conn = sqlite3.connect(queue)
        conn.execute("CREATE TABLE messages (session_id TEXT, status TEXT)")
        conn.executemany("INSERT INTO messages VALUES (?, ?)", [
            ("s1", "pending"), ("s1", "sent"), ("s1", "acknowledged"), ("other", "pending"),
        ])
        conn.commit(); conn.close()
        view = projects_api.project_view("p", root=root)
        self.assertEqual(view["control"]["queue_pending"], 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
