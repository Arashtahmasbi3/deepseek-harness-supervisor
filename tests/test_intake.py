"""Phase 4 tests: natural-language intake, versions and approval gate."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import supervisor.intake as intake  # noqa: E402
from supervisor.plan import Step, validate  # noqa: E402
from supervisor.planner import _assert_writable, coverage  # noqa: E402
from supervisor.runner import Supervisor  # noqa: E402
from supervisor.settings import Project  # noqa: E402


class TestGoalIntake(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="intake-"))

    def test_natural_text_creates_mission_and_goal_version(self):
        result = intake.create(
            "یک ابزار جمع دو عدد بساز؛ بدون کتابخانه خارجی؛ باید تست داشته باشد.",
            project="calc",
            root=self.root,
        )
        mission = result["mission"]
        project = Project("calc", root=self.root)
        self.assertTrue(mission["id"].startswith("m-"))
        self.assertEqual(mission["project"], "calc")
        self.assertTrue((project.state_dir / "raw-goal.txt").is_file())
        self.assertTrue(project.goal_path.is_file())
        self.assertIn("R1:", project.goal_path.read_text(encoding="utf-8"))
        self.assertEqual(mission["current_goal_version"], 1)
        self.assertTrue((project.state_dir / "versions" / "goal-v1.md").is_file())
        self.assertIn("goal not approved", intake.gate(project))

    def test_contradiction_marks_needs_clarification(self):
        result = intake.create(
            "یک ابزار سریع و دقیق بساز؛ بدون تست، اما تست کامل هم می‌خواهم.",
            project="contradiction",
            root=self.root,
        )
        mission = result["mission"]
        self.assertEqual(mission["status"], "needs_clarification")
        self.assertTrue(mission["goal"]["contradictions"])
        self.assertTrue(mission["goal"]["questions"])

    def test_answer_creates_new_goal_version_and_resets_approval(self):
        first = intake.create("یک ابزار ساده بساز", project="v", root=self.root)["mission"]
        intake.approve_goal("v", root=self.root)
        second = intake.add_answer("خروجی باید یک فایل README باشد.", "v", root=self.root)["mission"]
        self.assertEqual(second["current_goal_version"], 2)
        self.assertFalse(second["goal_approved"])
        self.assertEqual(len(second["goal_versions"]), 2)
        self.assertEqual(first["current_goal_version"], 1)

    def test_clarification_heading_is_not_a_requirement(self):
        intake.create("Build a small calculator with tests.", project="clar", root=self.root)
        mission = intake.add_answer(
            "No trailing newline; overwrite if it exists; no other files.",
            "clar",
            root=self.root,
        )["mission"]
        requirements = mission["goal"]["requirements"]
        self.assertFalse(any(item.lstrip().startswith("#") for item in requirements))
        self.assertTrue(any("No trailing newline" in item for item in requirements))

    def test_intake_does_not_enable_check_child_processes(self):
        created = intake.create("Create a small utility.", project="optin", root=self.root)
        project = created["project"]
        self.assertFalse((project.section("quality") or {}).get("allow_check_children", False))

    def test_custom_analyzer_is_used(self):
        def analyzer(text):
            return {
                "title": "T", "objective": text,
                "requirements": ["R"], "constraints": ["C"],
                "non_goals": [], "acceptance": ["A"],
                "questions": [], "ambiguities": [], "contradictions": [],
                "status": "goal_draft",
            }
        mission = intake.create("x", project="a", root=self.root, analyzer=analyzer)["mission"]
        self.assertEqual(mission["goal"]["title"], "T")
        self.assertEqual(mission["goal"]["requirements"], ["R"])


    def test_scheduler_refuses_unapproved_mission(self):
        from supervisor.scheduler import TaskScheduler

        intake.create("یک ابزار بساز", project="schedgate", root=self.root)
        scheduler = TaskScheduler(root=self.root, path=self.root / "logs" / "scheduler.json")
        with self.assertRaises(ValueError):
            scheduler.enqueue("schedgate")
        intake.approve_goal("schedgate", root=self.root)
        with self.assertRaises(ValueError):
            scheduler.enqueue("schedgate")


class TestPlanQualityGate(unittest.TestCase):
    def test_normalise_keeps_planning_fields(self):
        from supervisor.planner import normalise

        plan = normalise({"phases": [{"title": "p", "steps": [{
            "title": "t", "instruction": "i", "acceptance": ["a"],
            "checks": [{"type": "command", "run": "true"}],
            "file_scope": ["src/a.py"], "required_tests": ["unit"],
            "risk": "high", "parallelizable": False, "covers": ["R1"],
            "estimate": {"minutes": 5, "tokens": 100},
        }]}]})
        step = plan["phases"][0]["steps"][0]
        self.assertEqual(step["file_scope"], ["src/a.py"])
        self.assertEqual(step["required_tests"], ["unit"])
        self.assertEqual(step["risk"], "high")
        self.assertFalse(step["parallelizable"])
        self.assertEqual(step["covers"], ["R1"])
        self.assertEqual(step["estimate"]["minutes"], 5)

    def test_normalise_splits_chained_command_checks(self):
        from supervisor.planner import normalise
        from supervisor.security import _shell_metachar

        plan = normalise({"phases": [{"title": "p", "steps": [{
            "title": "t", "instruction": "i", "acceptance": ["a"],
            "checks": [{"type": "command", "name": "final", "run":
                'python -c "print(\'a;b\')" && python -m unittest -q; '
                'python -c "print(\'ok\')"'}],
        }]}]})
        checks = plan["phases"][0]["steps"][0]["checks"]
        runs = [item["run"] for item in checks]
        self.assertEqual(runs, [
            'python -c "print(\'a;b\')"',
            "python -m unittest -q",
            'python -c "print(\'ok\')"',
        ])
        self.assertTrue(all(not _shell_metachar(run) for run in runs))
        self.assertEqual([item["name"] for item in checks],
                         ["final [1]", "final [2]", "final [3]"])

    def test_command_checks_with_pipes_or_redirection_are_rejected(self):
        for run in ("python -m unittest | more", "python -c \"print(1)\" > out.txt"):
            with self.subTest(run=run):
                step = self._step(
                    checks=[{"type": "command", "run": run}],
                    command="python -c \"print(1)\"",
                )
                errors = validate(self.project, [step])
                self.assertTrue(any("shell chaining/redirection" in error for error in errors))

    def test_split_command_checks_run_through_supervisor_evidence(self):
        from supervisor import evidence
        from supervisor.planner import normalise

        plan = normalise({"phases": [{"title": "p", "steps": [{
            "title": "t", "instruction": "i", "acceptance": ["a"],
            "checks": [{"type": "command", "name": "final", "run":
                '{PY} -c "import sys; sys.exit(0)" && {PY} -c "print(\'ok\')"'}],
        }]}]})
        step = Step.from_dict(plan["phases"][0]["steps"][0], 0)
        with tempfile.TemporaryDirectory() as workspace:
            results = evidence.run_checks(
                Path(workspace), step, {"{PY}": sys.executable}, allow_children=False
            )
        self.assertTrue(results)
        self.assertTrue(all(result["ok"] for result in results))

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="quality-"))
        result = intake.create(
            "یک ابزار بساز؛ بدون کتابخانه خارجی؛ باید تست داشته باشد.",
            project="q", root=self.root,
        )
        self.project = Project("q", root=self.root)
        self.mission = result["mission"]

    def _step(self, **kw):
        data = dict(
            id="p1-1", title="one", instruction="فایل را بساز",
            acceptance=["کار می‌کند"],
            checks=[{"type": "file_exists", "path": "ok.txt"}],
            aspects=["functional"], covers=["R1"], risk="low",
            file_scope=["ok.txt"],
        )
        data.update(kw)
        return Step.from_dict(data, 0)

    def test_missing_acceptance_and_checks_are_rejected(self):
        errors = validate(self.project, [self._step(acceptance=[], checks=[])])
        self.assertTrue(any("acceptance" in e for e in errors))
        self.assertTrue(any("machine checks" in e for e in errors))

    def test_cycle_and_duplicate_are_rejected(self):
        a = self._step(id="a", title="a", instruction="a")
        b = self._step(id="b", title="b", instruction="b", depends_on=["a"])
        a.depends_on = ["b"]
        errors = validate(self.project, [a, b])
        self.assertTrue(any("cycle" in e for e in errors))
        c = self._step(id="c", title="a", instruction="a")
        self.assertTrue(any("duplicate" in e for e in validate(self.project, [a, c])))

    def test_oversized_and_escaping_scope_are_rejected(self):
        step = self._step(instruction="x" * 900, file_scope=["../secret.txt"])
        errors = validate(self.project, [step])
        self.assertTrue(any("too large" in e for e in errors))
        self.assertTrue(any("escapes workspace" in e for e in errors))

    def test_mission_requirement_must_be_covered(self):
        plan = {
            "phases": [{"id": "p1", "title": "p", "outcome": "", "steps": [
                {"id": "p1-1", "title": "one", "instruction": "کار",
                 "acceptance": ["a"], "checks": [{"type": "file_exists", "path": "x"}],
                 "aspects": ["functional"], "covers": []},
            ]}],
            "waived": {},
        }
        with self.assertRaises(Exception) as ctx:
            _assert_writable(plan, coverage(plan), project=self.project)
        self.assertIn("requirement R1", str(ctx.exception))

    def test_plan_gate_blocks_until_both_approvals(self):
        plan = {
            "phases": [{"id": "p1", "title": "p", "outcome": "", "steps": [
                {"id": "p1-1", "title": "one", "instruction": "یک فایل بساز",
                 "acceptance": ["فایل هست"],
                 "checks": [{"type": "command", "run": "python -c \"print('ok')\""}],
                 "command": "python -c \"print('ok')\"",
                 "aspects": ["functional"], "covers": ["R1"],
                 "file_scope": []},
            ]}],
            "waived": {},
        }
        # Use a script executor for a deterministic run after approval.
        cfg_path = self.project.dir / "config.json"
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        cfg["executor"]["mode"] = "script"
        cfg["judge"]["enabled"] = False
        cfg["git"]["enabled"] = False
        cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
        from supervisor.planner import write_plan
        write_plan(self.project, plan)
        intake.register_plan(self.project, plan)

        supervisor = Supervisor(self.project)
        supervisor.run()
        self.assertEqual(supervisor.snapshot()["phase"], "blocked")
        self.assertIn("goal not approved", supervisor.snapshot()["message"])

        intake.approve_goal("q", root=self.root)
        # A goal approval invalidates the plan approval; approve the plan too.
        intake.approve_plan("q", root=self.root)
        project = Project("q", root=self.root)
        state = json.loads((project.state_dir / "state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["phase"], "blocked")
        self.assertEqual(state["steps"]["p1-1"]["status"], "pending")

        supervisor = Supervisor(project)
        supervisor.run()
        self.assertEqual(supervisor.snapshot()["phase"], "done")


if __name__ == "__main__":
    unittest.main(verbosity=2)
