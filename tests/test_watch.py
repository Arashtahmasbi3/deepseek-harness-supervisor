"""Tests for the conservative project observer."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import supervisor.settings as settings
from supervisor import watch
from supervisor.settings import Project


def make_project(tmp: Path, with_state: dict | None = None) -> Project:
    settings.ROOT = tmp
    proj = tmp / "projects" / "t"
    (proj / "workspace").mkdir(parents=True)
    (proj / "state").mkdir(parents=True)
    (proj / "workspace" / "ok.txt").write_text("OK", encoding="utf-8")
    (proj / "config.json").write_text(json.dumps({
        "goal_file": "goal.md", "plan_file": "plan.json", "workspace": "workspace",
        "state_dir": "state",
        "executor": {"mode": "script"},
        "judge": {"enabled": True, "model": "qwen3:4b", "mode": "advisor"},
        "limits": {"max_attempts_per_step": 2},
        "watch": {"enabled": True, "require_ready": False},
        "git": {"enabled": False},
    }, ensure_ascii=False), encoding="utf-8")
    (proj / "goal.md").write_text("# goal\n", encoding="utf-8")
    (proj / "plan.json").write_text(json.dumps({"steps": [
        {"id": "s1", "title": "one", "instruction": "do one",
         "acceptance": ["ok"], "checks": [{"type": "file_exists", "path": "ok.txt"}],
         "command": "python -c \"print('ok')\""},
        {"id": "s2", "title": "two", "instruction": "do two",
         "acceptance": ["ok"], "checks": [{"type": "file_exists", "path": "ok.txt"}],
         "command": "python -c \"print('ok')\""},
    ]}, ensure_ascii=False), encoding="utf-8")
    if with_state is not None:
        (proj / "state" / "state.json").write_text(json.dumps(with_state), encoding="utf-8")
    return Project("t")


class TestFingerprint(unittest.TestCase):
    def test_changes_with_artifacts_but_not_git(self):
        tmp = Path(tempfile.mkdtemp(prefix="dsh-watch-fp-"))
        ws = tmp / "ws"
        (ws / ".git").mkdir(parents=True)
        (ws / "a.txt").write_text("a", encoding="utf-8")
        first = watch.fingerprint(ws)
        (ws / ".git" / "index").write_text("ignored", encoding="utf-8")
        self.assertEqual(first, watch.fingerprint(ws))
        (ws / "a.txt").write_text("changed", encoding="utf-8")
        self.assertNotEqual(first, watch.fingerprint(ws))


class TestOpenStep(unittest.TestCase):
    def test_reads_state_without_writing(self):
        tmp = Path(tempfile.mkdtemp(prefix="dsh-watch-open-"))
        project = make_project(tmp, {
            "steps": {
                "s1": {"status": "passed"},
                "s2": {"status": "pending"},
            }
        })
        state_before = (project.state_dir / "state.json").read_text(encoding="utf-8")
        step, status = watch._first_open_step(project)
        self.assertEqual(step.id, "s2")
        self.assertEqual(status, "pending")
        self.assertEqual(state_before, (project.state_dir / "state.json").read_text(encoding="utf-8"))

    def test_blocked_step_stops_the_observer(self):
        tmp = Path(tempfile.mkdtemp(prefix="dsh-watch-block-"))
        project = make_project(tmp, {"steps": {"s1": {"status": "blocked"}}})
        step, status = watch._first_open_step(project)
        self.assertIsNone(step)
        self.assertEqual(status, "blocked")


class TestObserveProject(unittest.TestCase):
    def test_disabled_watch_does_not_tick(self):
        tmp = Path(tempfile.mkdtemp(prefix="dsh-watch-disabled-"))
        project = make_project(tmp)
        cfg = json.loads((project.dir / "config.json").read_text(encoding="utf-8"))
        cfg["watch"] = {"enabled": False, "require_ready": False}
        (project.dir / "config.json").write_text(json.dumps(cfg), encoding="utf-8")
        project = Project("t")
        state = {"projects": {}}
        with patch.object(watch.loop, "tick") as tick:
            result = watch.observe_project(project, state, settle=0)
        self.assertIsNone(result)
        tick.assert_not_called()
        self.assertEqual(state["projects"]["t"]["status"], "watch_disabled")

    def test_waits_for_ready_signal(self):
        tmp = Path(tempfile.mkdtemp(prefix="dsh-watch-ready-"))
        project = make_project(tmp)
        cfg = json.loads((project.dir / "config.json").read_text(encoding="utf-8"))
        cfg["watch"] = {"enabled": True, "require_ready": True}
        (project.dir / "config.json").write_text(json.dumps(cfg), encoding="utf-8")
        project = Project("t")
        state = {"projects": {}}
        with patch.object(watch.guard, "is_ready", return_value=(True, "ok")), \
             patch.object(watch.loop, "tick") as tick:
            self.assertIsNone(watch.observe_project(project, state, settle=0))
            self.assertEqual(state["projects"]["t"]["status"], "waiting_for_ready")
            tick.assert_not_called()
            (project.state_dir / "READY-FOR-REVIEW").write_text("ready", encoding="utf-8")
            self.assertIsNone(watch.observe_project(project, state, settle=0))

    def test_waits_for_settle_and_ticks_once(self):
        tmp = Path(tempfile.mkdtemp(prefix="dsh-watch-observe-"))
        project = make_project(tmp)
        state = {"projects": {}}
        calls = []

        def fake_tick(p):
            calls.append(p.name)
            return {"step": "s1", "passed": True, "machine_ok": True,
                    "verdict": {"verdict": "pass", "confidence": 0.9}}

        with patch.object(watch.guard, "is_ready", return_value=(True, "ok")), \
             patch.object(watch.loop, "tick", side_effect=fake_tick), \
             patch.object(watch, "_save_state"):
            first = watch.observe_project(project, state, settle=0)
            second = watch.observe_project(project, state, settle=0)
            third = watch.observe_project(project, state, settle=0)

        self.assertIsNone(first)
        self.assertIsNotNone(second)
        self.assertIsNone(third)
        self.assertEqual(calls, ["t"])

    def test_judge_down_does_not_tick(self):
        tmp = Path(tempfile.mkdtemp(prefix="dsh-watch-down-"))
        project = make_project(tmp)
        state = {"projects": {}}
        with patch.object(watch.guard, "is_ready", return_value=(False, "model missing")), \
             patch.object(watch.loop, "tick") as tick:
            result = watch.observe_project(project, state, settle=0)
        self.assertIsNone(result)
        tick.assert_not_called()
        self.assertEqual(state["projects"]["t"]["status"], "judge_unavailable")


if __name__ == "__main__":
    unittest.main(verbosity=2)
