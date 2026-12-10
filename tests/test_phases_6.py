"""Phase 6: plan hash approval and one-command start."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from supervisor import __main__ as cli  # noqa: E402
from supervisor import intake  # noqa: E402
from supervisor.settings import Project  # noqa: E402


def make_project(root: Path) -> Project:
    base = root / "projects" / "p"
    (base / "workspace").mkdir(parents=True, exist_ok=True)
    (base / "state").mkdir(exist_ok=True)
    (base / "config.json").write_text(json.dumps({
        "executor": {"mode": "dsh"}, "judge": {"enabled": False}, "git": {"enabled": False},
    }), encoding="utf-8")
    (base / "goal.md").write_text("# goal\n", encoding="utf-8")
    (base / "plan.json").write_text(json.dumps({"steps": []}), encoding="utf-8")
    return Project("p", root=root)


class TestPlanHashGate(unittest.TestCase):
    def test_plan_change_invalidates_approval(self):
        root = Path(tempfile.mkdtemp(prefix="p6-"))
        project = make_project(root)
        plan_file = project.dir / "plan.json"
        digest = intake._plan_hash(project)
        intake._save(project, {
            "id": "m", "project": "p", "goal_approved": True, "plan_approved": True,
            "plan_hash": digest, "approval": {}, "plan_versions": [],
        })
        self.assertEqual(intake.gate(project), "")
        plan_file.write_text(json.dumps({"steps": [{"id": "new"}]}), encoding="utf-8")
        self.assertIn("plan changed", intake.gate(project))


class TestStartCommand(unittest.TestCase):
    def test_start_registers_draft_plan(self):
        root = Path(tempfile.mkdtemp(prefix="p6s-"))
        project = make_project(root)

        class Created(dict):
            def __init__(self):
                self["mission"] = {"id": "m", "status": "goal_draft"}
                self["project"] = project

        created = Created()
        args = type("Args", (), {"text": "goal", "project": "p", "llm": False,
                                 "rounds": 1, "from_raw": False})()
        with mock.patch("supervisor.intake.create", return_value=created), \
             mock.patch("supervisor.intake.approve_goal", return_value={}), \
             mock.patch("supervisor.preflight.check", return_value=(True, "ok")), \
             mock.patch("supervisor.planner.build", return_value={"plan": {"steps": []}}), \
             mock.patch("supervisor.intake.register_plan", return_value={"id": "m"}), \
             mock.patch("supervisor.intake.load", return_value={"id": "m"}), \
             mock.patch("supervisor.intake.summary", return_value={}):
            code = cli.cmd_start(args)
        self.assertEqual(code, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
