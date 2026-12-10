"""Phase 7 tests: task-aware suite selection, evidence, browser/visual probe."""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from supervisor.plan import Step  # noqa: E402
from supervisor.settings import Project  # noqa: E402
from supervisor.test_orchestrator import TestOrchestrator  # noqa: E402
from supervisor.test_profiles import affected_suites, detect_profile, profile_for  # noqa: E402


def make_python_project(root: Path, failing: bool = False) -> tuple[Project, Step]:
    project_dir = root / "projects" / "qa"
    workspace = project_dir / "workspace"
    workspace.mkdir(parents=True)
    (project_dir / "state").mkdir()
    (workspace / "calc.py").write_text(
        "def add(a, b):\n    return a - b\n" if failing
        else "def add(a, b):\n    return a + b\n", encoding="utf-8")
    (workspace / "test_calc.py").write_text(
        "import unittest\nfrom calc import add\n\n"
        "class T(unittest.TestCase):\n"
        "    def test_add(self):\n"
        "        self.assertEqual(add(2, 3), 5)\n", encoding="utf-8")
    (project_dir / "config.json").write_text(json.dumps({
        "executor": {"mode": "script"}, "judge": {"enabled": False},
        "git": {"enabled": False},
        "tests": {"profile": "python", "required": ["unit"],
                  "commands": {"unit": ["{PY} -m unittest discover -q"]}},
    }), encoding="utf-8")
    (project_dir / "goal.md").write_text("# qa\n", encoding="utf-8")
    step = Step.from_dict({
        "id": "s1", "title": "add", "instruction": "add",
        "acceptance": ["add(2,3)==5"],
        "checks": [{"type": "command", "run": "{PY} -m unittest discover -q"}],
        "file_scope": ["calc.py"],
    }, 0)
    (project_dir / "plan.json").write_text(json.dumps({"steps": [step.public()]}), encoding="utf-8")
    return Project("qa", root=root), step


class TestProfiles(unittest.TestCase):
    def test_python_detection(self):
        root = Path(tempfile.mkdtemp(prefix="prof-"))
        project, step = make_python_project(root)
        self.assertEqual(detect_profile(project), "python")
        profile = profile_for(project)
        self.assertIn("unit", profile["commands"])

    def test_affected_suites_for_api_auth_css_payment(self):
        root = Path(tempfile.mkdtemp(prefix="prof2-"))
        project, step = make_python_project(root)
        profile = profile_for(project)
        api = {item["suite"] for item in affected_suites(step, ["api/routes.py"], profile)}
        self.assertTrue({"api", "integration"}.issubset(api), api)
        auth = {item["suite"] for item in affected_suites(step, ["auth/login.py"], profile)}
        self.assertTrue({"authz", "security"}.issubset(auth))
        css = {item["suite"] for item in affected_suites(step, ["styles/main.css"], profile)}
        self.assertTrue({"ui", "visual"}.issubset(css))
        pay = {item["suite"] for item in affected_suites(step, ["payments/stripe.py"], profile)}
        self.assertTrue({"payment", "idempotency"}.issubset(pay))
        db = {item["suite"] for item in affected_suites(step, ["migrations/0001.py"], profile)}
        self.assertTrue({"migration", "data"}.issubset(db))
        regression = {item["suite"] for item in affected_suites(step, ["calc.py"], profile, regression=True)}
        self.assertTrue({"unit", "integration"}.issubset(regression))


class TestOrchestratorSuite(unittest.TestCase):
    def test_passing_suite_and_report(self):
        root = Path(tempfile.mkdtemp(prefix="orch-"))
        project, step = make_python_project(root)
        orch = TestOrchestrator(project, step)
        report = orch.run(files=["calc.py"])
        self.assertTrue(report["ok"], report)
        self.assertTrue(Path(report["report_json"]).is_file())
        self.assertTrue(Path(report["report_md"]).is_file())
        unit = next(item for item in report["results"] if item["suite"] == "unit")
        self.assertEqual(unit["status"], "pass")
        self.assertIn("Ran 1 test", unit["output"])
        self.assertIn("git_head", report["environment"])

    def test_failure_is_reported_with_evidence(self):
        root = Path(tempfile.mkdtemp(prefix="orch-fail-"))
        project, step = make_python_project(root, failing=True)
        orch = TestOrchestrator(project, step)
        report = orch.run(files=["calc.py"])
        self.assertFalse(report["ok"])
        unit = next(item for item in report["results"] if item["suite"] == "unit")
        self.assertEqual(unit["status"], "fail")
        self.assertTrue(Path(unit["log"]).is_file())
        self.assertIn("FAILED", unit["output"])

    def test_skipped_required_suite_is_not_ok(self):
        root = Path(tempfile.mkdtemp(prefix="orch-skip-"))
        project, step = make_python_project(root)
        cfg = json.loads((project.dir / "config.json").read_text(encoding="utf-8"))
        cfg["tests"]["commands"] = {"unit": []}
        (project.dir / "config.json").write_text(json.dumps(cfg), encoding="utf-8")
        project = Project("qa", root=root)
        report = TestOrchestrator(project, step).run(files=["calc.py"])
        self.assertFalse(report["ok"])


def _playwright_available() -> bool:
    return (ROOT / "_e2e" / "pw" / "node_modules" / "playwright-core").is_dir() and shutil.which("node") is not None


class TestBrowserOptional(unittest.TestCase):
    @unittest.skipUnless(_playwright_available(), "playwright-core/Node not installed")
    def test_browser_screenshot_and_visual_baseline(self):
        root = Path(tempfile.mkdtemp(prefix="browser-"))
        project_dir = root / "projects" / "web"
        workspace = project_dir / "workspace"
        workspace.mkdir(parents=True)
        (project_dir / "state").mkdir()
        (workspace / "index.html").write_text(
            "<html><head><title>QA</title><style>body{background:#fff}</style></head>"
            "<body><h1>Hello</h1></body></html>", encoding="utf-8")
        (workspace / "styles.css").write_text("body { color: #111; }\n", encoding="utf-8")
        (project_dir / "config.json").write_text(json.dumps({
            "executor": {"mode": "script"}, "judge": {"enabled": False},
            "git": {"enabled": False},
            "tests": {
                "profile": "web", "required": ["unit"],
                "commands": {"unit": ["{PY} -c \"print('ok')\""]},
                "browser": {"url": (workspace / "index.html").as_uri(), "name": "home",
                            "video": False, "wait_ms": 50},
            },
        }), encoding="utf-8")
        (project_dir / "goal.md").write_text("# web\n", encoding="utf-8")
        step = Step.from_dict({
            "id": "s1", "title": "ui", "instruction": "ui", "acceptance": ["page"],
            "checks": [{"type": "file_exists", "path": "index.html"}],
            "file_scope": ["index.html", "styles.css"],
        }, 0)
        (project_dir / "plan.json").write_text(json.dumps({"steps": [step.public()]}), encoding="utf-8")
        project = Project("web", root=root)
        report = TestOrchestrator(project, step).run(files=["styles.css"])
        self.assertTrue(report["ok"], report)
        browser = next(item for item in report["results"] if item["suite"] == "browser")
        self.assertEqual(browser["status"], "pass")
        self.assertTrue(Path(browser["screenshot"]).is_file())
        visual = next(item for item in report["results"] if item["suite"] == "visual")
        self.assertIn(visual["status"], {"baseline-created", "pass"})
        second = TestOrchestrator(project, step).run(files=["styles.css"])
        visual2 = next(item for item in second["results"] if item["suite"] == "visual")
        self.assertEqual(visual2["status"], "pass")


if __name__ == "__main__":
    unittest.main(verbosity=2)
