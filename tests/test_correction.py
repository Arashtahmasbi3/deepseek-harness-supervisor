"""Phase 6 tests: real failing test → issue → Revision → fix → independent verify."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from supervisor.agent_adapters import ProducerAdapter  # noqa: E402
from supervisor.agent_comm import AgentCommunicationLayer  # noqa: E402
from supervisor.correction import ClosedLoopCorrector, IndependentReviewer, Verifier  # noqa: E402
from supervisor.issues import IssueStore, detect, record  # noqa: E402
from supervisor.plan import Step  # noqa: E402
from supervisor.revision import RevisionStore  # noqa: E402
from supervisor.settings import Project  # noqa: E402


class Fixer(ProducerAdapter):
    name = "fixer"

    def __init__(self, fix: bool = True, outside: bool = False):
        self.fix = fix
        self.outside = outside
        self.calls = 0

    def capabilities(self):
        return {"producer": "fixer", "streaming": True, "events": True,
                "mid_turn_prompt": True, "cancel": True, "resume": True}

    def start(self, session, workspace):
        return {"ok": True}

    def send(self, session, text, timeout, on_event=None):
        self.calls += 1
        workspace = Path(session.get("workspace") or ".")
        if self.fix:
            (workspace / "calc.py").write_text(
                "def add(a, b):\n    return a + b\n", encoding="utf-8"
            )
        if self.outside:
            (workspace / "outside.py").write_text("x = 1\n", encoding="utf-8")
        return {"ok": True, "final": "fixed" if self.fix else "no change",
                "status": "idle", "events": []}


class NoFix(Fixer):
    def __init__(self):
        super().__init__(fix=False)


class RejectingReviewer:
    def review(self, *args, **kwargs):
        return {"verdict": "fail", "reason": "independent reviewer rejected",
                "gaps": ["not good"], "confidence": 0.9}


class ProjectFixture:
    def __init__(self, root: Path, scope=("calc.py",)):
        self.root = root
        project_dir = root / "projects" / "bug"
        workspace = project_dir / "workspace"
        workspace.mkdir(parents=True)
        (workspace / "calc.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
        (workspace / "test_calc.py").write_text(
            "import unittest\nfrom calc import add\n\n"
            "class T(unittest.TestCase):\n"
            "    def test_add(self):\n"
            "        self.assertEqual(add(2, 3), 5)\n",
            encoding="utf-8",
        )
        (project_dir / "state").mkdir()
        (project_dir / "config.json").write_text(json.dumps({
            "executor": {"mode": "script", "timeout_s": 30},
            "judge": {"enabled": False},
            "git": {"enabled": True},
            "correction": {"enabled": True, "regression_commands": []},
        }), encoding="utf-8")
        # A real repo makes diff/scope evidence available (the production path).
        subprocess.run(["git", "init", "-q"], cwd=workspace, check=False)
        subprocess.run(["git", "config", "user.email", "test@example.invalid"], cwd=workspace, check=False)
        subprocess.run(["git", "config", "user.name", "test"], cwd=workspace, check=False)
        subprocess.run(["git", "add", "-A"], cwd=workspace, check=False)
        subprocess.run(["git", "commit", "-qm", "buggy baseline"], cwd=workspace, check=False)
        (project_dir / "goal.md").write_text("# fix add\n", encoding="utf-8")
        self.step = Step.from_dict({
            "id": "s1", "title": "fix add", "instruction": "fix add",
            "acceptance": ["add(2,3) == 5"],
            "checks": [{"type": "command", "run": "{PY} -m unittest discover -q"}],
            "file_scope": list(scope), "required_tests": ["unit"],
        }, 0)
        (project_dir / "plan.json").write_text(
            json.dumps({"steps": [self.step.public()]}), encoding="utf-8"
        )
        self.project = Project("bug", root=root)

    def layer(self, adapter):
        return AgentCommunicationLayer(
            root=self.root, adapters=[adapter],
            queue_path=self.root / "queue.sqlite",
            sessions_path=self.root / "sessions.json",
        )


class TestIssueDetection(unittest.TestCase):
    def test_real_failure_is_detected_and_deduplicated(self):
        root = Path(tempfile.mkdtemp(prefix="issue-"))
        fixture = ProjectFixture(root)
        evidence = Verifier(fixture.project, fixture.step).run()
        found = detect(fixture.project, fixture.step,
                       checks=evidence["checks"], files=evidence["files"],
                       diff=evidence["diff"])
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].category, "test")
        self.assertEqual(found[0].severity, "high")
        store = IssueStore(fixture.project)
        first, created = store.add(found[0])
        second, created_again = store.add(found[0])
        self.assertTrue(created)
        self.assertFalse(created_again)
        self.assertEqual(store.all()[0]["occurrences"], 2)

    def test_scope_issue(self):
        root = Path(tempfile.mkdtemp(prefix="scope-"))
        fixture = ProjectFixture(root)
        found = detect(fixture.project, fixture.step, files=["outside.py"])
        self.assertTrue(any(issue.category == "scope" for issue in found))


class TestClosedLoop(unittest.TestCase):
    def test_real_bug_is_fixed_and_accepted(self):
        root = Path(tempfile.mkdtemp(prefix="loop-"))
        fixture = ProjectFixture(root)
        fixer = Fixer()
        layer = fixture.layer(fixer)
        corrector = ClosedLoopCorrector(fixture.project, fixture.step, layer=layer,
                                        max_attempts=2, timeout=30)
        result = corrector.run()
        self.assertTrue(result["accepted"], result)
        self.assertFalse(result["escalated"])
        self.assertEqual(fixer.calls, 1, result)
        self.assertTrue(Path(fixture.project.workspace / "calc.py").read_text(
            encoding="utf-8").endswith("a + b\n"))
        revisions = RevisionStore(fixture.project).all()
        self.assertEqual(len(revisions), 1)
        self.assertEqual(revisions[0]["status"], "accepted")
        self.assertTrue(revisions[0]["after"]["checks"][0]["ok"])

    def test_no_progress_escalates_to_human(self):
        root = Path(tempfile.mkdtemp(prefix="stuck-"))
        fixture = ProjectFixture(root)
        fixer = NoFix()
        layer = fixture.layer(fixer)
        corrector = ClosedLoopCorrector(fixture.project, fixture.step, layer=layer,
                                        max_attempts=3, timeout=30)
        result = corrector.run()
        self.assertTrue(result["escalated"], result)
        self.assertFalse(result["accepted"])
        self.assertTrue(Path(result["escalation_file"]).is_file())
        self.assertIn("no progress", result["reason"])
        revisions = RevisionStore(fixture.project).all()
        self.assertGreaterEqual(len(revisions), 2)

    def test_reviewer_rejection_creates_another_revision(self):
        root = Path(tempfile.mkdtemp(prefix="review-"))
        fixture = ProjectFixture(root)
        fixer = Fixer()
        layer = fixture.layer(fixer)
        corrector = ClosedLoopCorrector(fixture.project, fixture.step, layer=layer,
                                        reviewer=RejectingReviewer(), max_attempts=2,
                                        timeout=30)
        result = corrector.run()
        self.assertTrue(result["escalated"] or result["accepted"] is False)
        self.assertGreaterEqual(len(RevisionStore(fixture.project).all()), 1)

    def test_regression_orchestrator_is_attached_to_revision(self):
        root = Path(tempfile.mkdtemp(prefix="regression-"))
        fixture = ProjectFixture(root)
        cfg = json.loads((fixture.project.dir / "config.json").read_text(encoding="utf-8"))
        cfg["tests"] = {
            "enabled": True, "profile": "python", "required": ["unit"],
            "commands": {"unit": ["{PY} -m unittest discover -q"]},
        }
        (fixture.project.dir / "config.json").write_text(json.dumps(cfg), encoding="utf-8")
        fixture.project = Project("bug", root=root)
        fixer = Fixer()
        layer = fixture.layer(fixer)
        corrector = ClosedLoopCorrector(fixture.project, fixture.step, layer=layer,
                                        max_attempts=1, timeout=30)
        result = corrector.run()
        self.assertTrue(result["accepted"], result)
        revision = RevisionStore(fixture.project).all()[0]
        self.assertIsNotNone(revision["after"].get("tests"))
        self.assertTrue(revision["after"]["tests"]["ok"])
        self.assertTrue(Path(revision["after"]["tests"]["report_json"]).is_file())

    def test_scope_violation_is_caught(self):
        root = Path(tempfile.mkdtemp(prefix="scope-loop-"))
        fixture = ProjectFixture(root)
        fixer = Fixer(fix=True, outside=True)
        layer = fixture.layer(fixer)
        corrector = ClosedLoopCorrector(fixture.project, fixture.step, layer=layer,
                                        max_attempts=1, timeout=30)
        result = corrector.run()
        self.assertFalse(result["accepted"])
        self.assertTrue(result["escalated"])
        self.assertTrue(Path(fixture.project.state_dir / "ESCALATION.md").is_file())


if __name__ == "__main__":
    unittest.main(verbosity=2)
