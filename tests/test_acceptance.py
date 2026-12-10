"""Phase 2 tests: external acceptance integrity, command-check gate, human veto."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from supervisor import acceptance, gate  # noqa: E402
from supervisor.plan import Step, validate  # noqa: E402
from supervisor.settings import Project  # noqa: E402


def make_project(root: Path, quality: dict | None = None) -> Project:
    project_dir = root / "projects" / "acc"
    (project_dir / "workspace").mkdir(parents=True, exist_ok=True)
    (project_dir / "state").mkdir(exist_ok=True)
    (project_dir / "config.json").write_text(json.dumps({
        "executor": {"mode": "dsh"}, "judge": {"enabled": False},
        "git": {"enabled": False},
        "quality": quality or {"require_command_check": True,
                               "judge_high_confidence_veto": True,
                               "judge_veto_confidence": 0.8},
    }), encoding="utf-8")
    (project_dir / "goal.md").write_text("# acc\n", encoding="utf-8")
    (project_dir / "plan.json").write_text(json.dumps({"steps": []}), encoding="utf-8")
    return Project("acc", root=root)


class TestAcceptance(unittest.TestCase):
    def test_external_checks_are_hash_guarded(self):
        root = Path(tempfile.mkdtemp(prefix="acc-"))
        project = make_project(root)
        step = Step.from_dict({
            "id": "s1", "title": "code", "instruction": "do",
            "acceptance": ["works"],
            "checks": [{"type": "command", "run": "python -c \"print(1)\""}],
            "file_scope": ["x.py"],
        }, 0)
        store = acceptance.AcceptanceStore(project)
        store.sync([step.public()])
        self.assertTrue(store.step_path("s1").is_file())
        checks, error = store.checks_for(step)
        self.assertEqual(error, "")
        self.assertEqual(checks[0]["type"], "command")
        payload = json.loads(store.step_path("s1").read_text(encoding="utf-8"))
        payload["checks"] = [{"type": "file_exists", "path": "x.py"}]
        store.step_path("s1").write_text(json.dumps(payload), encoding="utf-8")
        checks, error = store.checks_for(step)
        self.assertIn("hash mismatch", error)
        self.assertEqual(checks, [])

    def test_code_step_needs_command_check(self):
        root = Path(tempfile.mkdtemp(prefix="acc-q-"))
        project = make_project(root)
        step = Step.from_dict({
            "id": "s1", "title": "code", "instruction": "do",
            "acceptance": ["works"],
            "checks": [{"type": "file_exists", "path": "x.py"}],
            "file_scope": ["x.py"],
        }, 0)
        errors = validate(project, [step])
        self.assertTrue(any("command check" in item for item in errors), errors)

    def test_quality_gate_does_not_require_command_for_legacy_config(self):
        root = Path(tempfile.mkdtemp(prefix="acc-legacy-"))
        project = make_project(root, {"require_command_check": False})
        step = Step.from_dict({
            "id": "s1", "title": "doc", "instruction": "do",
            "acceptance": ["works"],
            "checks": [{"type": "file_exists", "path": "x.py"}],
            "file_scope": ["x.py"],
        }, 0)
        self.assertFalse(any("command check" in item for item in validate(project, [step])))


class TestHumanVeto(unittest.TestCase):
    def test_high_confidence_fail_needs_human(self):
        root = Path(tempfile.mkdtemp(prefix="human-"))
        project = make_project(root)
        human, reason = gate.needs_human(project, {
            "verdict": "fail", "confidence": 0.95, "gaps": ["wrong"],
        })
        self.assertTrue(human)
        self.assertIn("human", reason)

    def test_low_confidence_or_disabled_does_not_veto(self):
        root = Path(tempfile.mkdtemp(prefix="human2-"))
        project = make_project(root)
        self.assertFalse(gate.needs_human(project, {
            "verdict": "fail", "confidence": 0.5,
        })[0])
        project = make_project(root, {"judge_high_confidence_veto": False})
        self.assertFalse(gate.needs_human(project, {
            "verdict": "fail", "confidence": 0.99,
        })[0])


if __name__ == "__main__":
    unittest.main(verbosity=2)
