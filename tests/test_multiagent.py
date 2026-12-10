"""Phase 9 tests: specialized reviewers, board, performance, budget and prompts."""
from __future__ import annotations

import json
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from supervisor.agent_adapters import ProducerAdapter, ProducerRegistry  # noqa: E402
from supervisor.multiagent import (  # noqa: E402
    AgentSelector, ArchitectureReviewer, BudgetManager, ParallelExecutor,
    PerformanceStore, ReviewBoard, SecurityReviewer, TestEngineer, UIReviewer,
)
from supervisor.prompts import PromptRegistry  # noqa: E402
from supervisor.settings import Project  # noqa: E402


def make_project(root: Path, config: dict | None = None) -> Project:
    project_dir = root / "projects" / "p"
    (project_dir / "workspace").mkdir(parents=True)
    (project_dir / "state").mkdir()
    (project_dir / "config.json").write_text(json.dumps(config or {
        "executor": {"mode": "script"}, "judge": {"enabled": False},
        "git": {"enabled": False},
    }), encoding="utf-8")
    (project_dir / "goal.md").write_text("# p\n", encoding="utf-8")
    (project_dir / "plan.json").write_text(json.dumps({"steps": []}), encoding="utf-8")
    return Project("p", root=root)


class FakeReviewer:
    name = "fake"
    domain = "fake"
    weight = 1.0

    def __init__(self, status="pass", delay=0.0):
        self.status = status
        self.delay = delay

    def review(self, *args, **kwargs):
        time.sleep(self.delay)
        return {"reviewer": self.name, "domain": self.domain,
                "verdict": self.status, "status": self.status,
                "reason": self.status, "confidence": 0.9, "severity": "medium",
                "findings": [], "weight": self.weight}


class TestReviewers(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="multi-"))
        self.project = make_project(self.root)

    def test_security_reviewer_catches_secret(self):
        verdict = SecurityReviewer().review(
            self.project, None, None,
            {"files": ["config.py"], "diff": 'api_key = "sk-secret"', "tests": {}}, [],
        )
        self.assertEqual(verdict["verdict"], "fail")

    def test_ui_requires_evidence(self):
        evidence = {"files": ["styles/main.css"], "diff": "x", "tests": {"results": []}}
        verdict = UIReviewer().review(self.project, None, None, evidence, [])
        self.assertEqual(verdict["verdict"], "fail")
        evidence["tests"] = {"ok": True, "results": [
            {"suite": "browser", "status": "pass", "console_errors": [], "page_errors": [],
             "http_errors": []},
        ]}
        self.assertEqual(UIReviewer().review(self.project, None, None, evidence, [])["verdict"],
                         "pass")

    def test_architecture_scope(self):
        verdict = ArchitectureReviewer().review(
            self.project, None, None, {"files": ["a.py"], "outside_scope": ["x.py"],
                                       "diff": "x"}, [],
        )
        self.assertEqual(verdict["verdict"], "fail")

    def test_test_engineer_requires_test_evidence(self):
        verdict = TestEngineer().review(self.project, None, None, {"files": [], "tests": None}, [])
        self.assertEqual(verdict["verdict"], "fail")

    def test_board_parallel_and_disagreement(self):
        board = ReviewBoard([FakeReviewer("pass", 0.1), FakeReviewer("fail", 0.1)], max_workers=2)
        started = time.monotonic()
        result = board.review(self.project, None, None, {}, [])
        self.assertLess(time.monotonic() - started, 0.5)
        self.assertEqual(result["verdict"], "fail")
        self.assertTrue(result["disagreement"])
        self.assertTrue(result["requires_human"])

    def test_security_veto_cannot_be_outvoted(self):
        class SecurityFail(FakeReviewer):
            name = "security"
            domain = "security"

        board = ReviewBoard([SecurityFail("fail"), FakeReviewer("pass"),
                             FakeReviewer("pass")], max_workers=3)
        result = board.review(self.project, None, None, {}, [])
        self.assertEqual(result["verdict"], "fail")
        self.assertTrue(result["security_veto"])


class TestParallelAndBudget(unittest.TestCase):
    def test_parallel_executor_priority(self):
        order = []

        def make(name):
            return lambda: order.append(name)

        executor = ParallelExecutor(max_workers=2)
        result = executor.run([
            {"name": "low", "priority": 0, "fn": make("low")},
            {"name": "high", "priority": 10, "fn": make("high")},
        ])
        self.assertTrue(all(item["ok"] for item in result))

    def test_budget_blocks_hard_limit(self):
        root = Path(tempfile.mkdtemp(prefix="budget-"))
        project = make_project(root, {
            "executor": {"mode": "script"}, "judge": {"enabled": False},
            "git": {"enabled": False},
            "budget": {"max_tokens": 100, "max_cost_usd": 1.0, "hard": True},
        })
        (project.state_dir / "state.json").write_text(json.dumps({
            "stats": {"total_tokens": 90}, "steps": {},
        }), encoding="utf-8")
        budget = BudgetManager(project)
        self.assertFalse(budget.check(tokens=20)["ok"])
        self.assertTrue(budget.check(tokens=5)["ok"])
        self.assertEqual(budget.status()["used_tokens"], 90)


class TestPerformance(unittest.TestCase):
    def test_performance_metrics_and_ranking(self):
        root = Path(tempfile.mkdtemp(prefix="perf-"))
        store = PerformanceStore(root / "perf.json")
        store.record("dsh", "code", ok=True, revisions=1, tokens=100, duration_s=2)
        store.record("dsh", "code", ok=False, revisions=2, tokens=50, duration_s=3)
        store.record("headless", "code", ok=True, revisions=0, tokens=20, duration_s=1)
        metrics = store.metrics("dsh", "code")
        self.assertEqual(metrics["runs"], 2)
        self.assertEqual(metrics["success_rate"], 0.5)
        self.assertEqual(metrics["revisions"], 3)
        ranking = store.ranking("code")
        self.assertEqual(ranking[0]["agent"], "headless")
        report = store.report(30)
        self.assertIn("agents", report)

    def test_agent_selector_uses_performance(self):
        class A(ProducerAdapter):
            name = "a"
            def capabilities(self):
                return {"streaming": True}
        class B(ProducerAdapter):
            name = "b"
            def capabilities(self):
                return {"streaming": True}
        root = Path(tempfile.mkdtemp(prefix="sel-"))
        store = PerformanceStore(root / "perf.json")
        store.record("a", "code", ok=False)
        store.record("b", "code", ok=True)
        selector = AgentSelector(ProducerRegistry([A(), B()]), store)
        result = selector.select("code", requires=["streaming"])
        self.assertEqual(result["selected"], "b")
        self.assertTrue(result["candidates"])


class TestPromptRegistry(unittest.TestCase):
    def test_versions_eval_and_explicit_activation(self):
        root = Path(tempfile.mkdtemp(prefix="prompt-"))
        project = make_project(root)
        registry = PromptRegistry(project)
        first = registry.register("planner", "Plan carefully.", activate=True)
        optimized = registry.optimize("planner", ["missing acceptance"])
        self.assertNotEqual(first["version"], optimized["version"])
        evaluation = registry.evaluate("planner", optimized["version"],
                                       [{"ok": True}, {"ok": False}])
        self.assertEqual(evaluation["score"], 0.5)
        with self.assertRaises(PermissionError):
            registry.activate("planner", optimized["version"])
        registry.activate("planner", optimized["version"], approved=True)
        self.assertEqual(registry.get("planner")["version"], optimized["version"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
