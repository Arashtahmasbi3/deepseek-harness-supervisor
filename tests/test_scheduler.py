"""Phase 3 scheduler tests: priority, capacity, dependencies, pause/cancel,
retry/backoff, persistence and restart recovery."""
from __future__ import annotations

import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import supervisor.settings as settings  # noqa: E402
from supervisor.scheduler import TaskScheduler  # noqa: E402


def make_root() -> Path:
    root = Path(tempfile.mkdtemp(prefix="sched-"))
    for name in ("p1", "p2", "p3"):
        d = root / "projects" / name
        d.mkdir(parents=True)
        (d / "config.json").write_text(json.dumps({
            "executor": {"mode": "dsh"},
            "judge": {"enabled": False},
            "git": {"enabled": False},
            "goal_file": "goal.md", "plan_file": "plan.json",
            "workspace": "workspace", "state_dir": "state",
        }), encoding="utf-8")
        (d / "goal.md").write_text("# goal\n", encoding="utf-8")
        (d / "plan.json").write_text(json.dumps({"steps": []}), encoding="utf-8")
    return root


class FakeRunner:
    def __init__(self, results=None, wait: threading.Event | None = None):
        self.calls: list[str] = []
        self.results = list(results or [])
        self.wait = wait
        self.started = threading.Event()

    def __call__(self, task):
        self.calls.append(task["project"])
        self.started.set()
        if self.wait is not None:
            self.wait.wait(timeout=10)
        if self.results:
            return self.results.pop(0)
        return {"ok": True, "phase": "done", "message": "ok"}


class TestScheduler(unittest.TestCase):
    def setUp(self):
        self.root = make_root()
        self.path = self.root / "logs" / "scheduler.json"

    def sched(self, runner=None, **kw):
        return TaskScheduler(root=self.root, path=self.path, runner=runner, **kw)

    def test_priority_order(self):
        runner = FakeRunner()
        s = self.sched(runner)
        s.enqueue("p1", priority=1)
        s.enqueue("p2", priority=9)
        s.drain(timeout=10)
        self.assertEqual(runner.calls, ["p2", "p1"])
        self.assertEqual({t["status"] for t in s.tasks()}, {"completed"})

    def test_concurrency_cap(self):
        barrier = threading.Barrier(2)
        def runner(task):
            barrier.wait(timeout=5)
            return {"ok": True, "phase": "done"}
        s = self.sched(runner, max_concurrency=2)
        s.enqueue("p1")
        s.enqueue("p2")
        started = s.tick()
        self.assertEqual(len(started), 2)
        self.assertTrue(s.wait_idle(timeout=10))
        self.assertEqual({t["status"] for t in s.tasks()}, {"completed"})

    def test_dependencies_wait_for_prerequisite(self):
        runner = FakeRunner()
        s = self.sched(runner)
        first = s.enqueue("p1")
        second = s.enqueue("p2", depends_on=[first["id"]])
        s.drain(timeout=10)
        self.assertEqual(runner.calls, ["p1", "p2"])
        self.assertEqual(s.get(second["id"])["status"], "completed")

    def test_dependency_failure_blocks_child(self):
        runner = FakeRunner(results=[
            {"ok": False, "phase": "error", "transient": False, "message": "bad"},
        ])
        s = self.sched(runner)
        first = s.enqueue("p1", max_attempts=1)
        second = s.enqueue("p2", depends_on=[first["id"]])
        s.drain(timeout=10)
        self.assertEqual(s.get(second["id"])["status"], "blocked")
        self.assertIn("dependency", s.get(second["id"])["last_error"])

    def test_pause_and_resume(self):
        runner = FakeRunner()
        s = self.sched(runner)
        s.enqueue("p1")
        s.pause()
        self.assertEqual(s.tick(), [])
        self.assertTrue(s.status()["paused"])
        s.resume()
        s.drain(timeout=10)
        self.assertEqual(runner.calls, ["p1"])

    def test_cancel_pending(self):
        runner = FakeRunner()
        s = self.sched(runner)
        task = s.enqueue("p1")
        self.assertTrue(s.cancel(task["id"]))
        self.assertEqual(s.tick(), [])
        self.assertEqual(runner.calls, [])
        self.assertEqual(s.get(task["id"])["status"], "cancelled")

    def test_cancel_running(self):
        release = threading.Event()
        runner = FakeRunner(wait=release)
        s = self.sched(runner)
        task = s.enqueue("p1")
        s.tick()
        self.assertTrue(runner.started.wait(timeout=5))
        self.assertTrue(s.cancel(task["id"]))
        release.set()
        self.assertTrue(s.wait_idle(timeout=10))
        self.assertEqual(s.get(task["id"])["status"], "cancelled")

    def test_retry_with_backoff(self):
        runner = FakeRunner(results=[
            {"ok": False, "phase": "error", "transient": True, "message": "temporary"},
            {"ok": True, "phase": "done", "message": "ok"},
        ])
        s = self.sched(runner, backoff_base_s=0)
        task = s.enqueue("p1", max_attempts=2)
        s.drain(timeout=10)
        self.assertEqual(runner.calls, ["p1", "p1"])
        self.assertEqual(s.get(task["id"])["attempts"], 2)
        self.assertEqual(s.get(task["id"])["status"], "completed")

    def test_completed_task_is_not_enqueued_again(self):
        runner = FakeRunner()
        s = self.sched(runner)
        task = s.enqueue("p1")
        s.drain(timeout=10)
        again = s.enqueue("p1")
        self.assertTrue(again.get("already_completed"))
        self.assertEqual(again["id"], task["id"])
        s.drain(timeout=10)
        self.assertEqual(runner.calls, ["p1"])

    def test_queue_survives_restart(self):
        s = self.sched(FakeRunner())
        task = s.enqueue("p1")
        # A new scheduler instance reads the same queue document.
        s2 = self.sched(FakeRunner())
        self.assertEqual(s2.get(task["id"])["status"], "pending")
        self.assertEqual(len(s2.tasks()), 1)

    def test_interrupted_task_recovers_after_restart(self):
        s = self.sched(FakeRunner())
        task = s.enqueue("p1")
        live = s.data["tasks"][task["id"]]
        live["status"] = "running"
        live["owner_pid"] = 999999
        live["heartbeat_at"] = 0
        live["attempts"] = 1
        s._save()
        s2 = self.sched(FakeRunner(), stuck_after_s=0)
        recovered = s2.get(task["id"])
        self.assertIn(recovered["status"], {"retry_wait", "failed"})
        self.assertEqual(recovered["owner_pid"], 0)

    def test_stuck_recovery_with_dead_owner(self):
        s = self.sched(FakeRunner())
        task = s.enqueue("p1")
        live = s.data["tasks"][task["id"]]
        live["status"] = "running"
        live["owner_pid"] = 999999
        live["heartbeat_at"] = 0
        live["attempts"] = 1
        s._save()
        self.assertTrue(s.recover_stuck())
        self.assertEqual(s.get(task["id"])["status"], "retry_wait")

    def test_project_lock_defers_task(self):
        from supervisor.locks import ProjectLockManager

        runner = FakeRunner()
        s = self.sched(runner)
        project = type("P", (), {"name": "p1", "dir": self.root / "projects" / "p1"})()
        manager = ProjectLockManager(root=self.root)
        handle = manager.acquire(project, mode="run")
        try:
            task = s.enqueue("p1")
            self.assertEqual(s.tick(), [])
            self.assertEqual(runner.calls, [])
            self.assertEqual(s.get(task["id"])["status"], "pending")
        finally:
            handle.release()
        # The deferred task gets a short not_before; clear it for the test.
        with s.lock:
            s.data["tasks"][task["id"]]["not_before"] = 0
            s._save()
        s.drain(timeout=10)
        self.assertEqual(runner.calls, ["p1"])

    def test_events_are_written(self):
        s = self.sched(FakeRunner())
        s.enqueue("p1")
        text = (self.root / "logs" / "scheduler-events.jsonl").read_text(encoding="utf-8")
        self.assertIn("enqueued", text)
        self.assertIn("p1", text)


class TestDefaultRunnerIntegration(unittest.TestCase):
    def test_scheduler_runs_a_real_script_project(self):
        root = Path(tempfile.mkdtemp(prefix="sched-real-"))
        project = root / "projects" / "t"
        (project / "workspace").mkdir(parents=True)
        (project / "state").mkdir(parents=True)
        (project / "workspace" / "ok.txt").write_text("OK", encoding="utf-8")
        (project / "config.json").write_text(json.dumps({
            "goal_file": "goal.md", "plan_file": "plan.json",
            "workspace": "workspace", "state_dir": "state",
            "executor": {"mode": "script"},
            "judge": {"enabled": False},
            "git": {"enabled": False},
            "limits": {"max_attempts_per_step": 2},
        }), encoding="utf-8")
        (project / "goal.md").write_text("# goal\n", encoding="utf-8")
        (project / "plan.json").write_text(json.dumps({"steps": [{
            "id": "s1", "title": "one", "instruction": "no-op",
            "acceptance": ["ok"], "checks": [{"type": "file_exists", "path": "ok.txt"}],
            "command": "python -c \"print('ok')\"",
        }]}), encoding="utf-8")
        old_root = settings.ROOT
        settings.ROOT = root
        try:
            s = TaskScheduler(root=root, path=root / "logs" / "scheduler.json",
                             max_concurrency=1, backoff_base_s=0)
            task = s.enqueue("t")
            s.drain(timeout=30)
            self.assertEqual(s.get(task["id"])["status"], "completed", s.status())
            state = json.loads((project / "state" / "state.json").read_text(encoding="utf-8"))
            self.assertEqual(state["phase"], "done")
            self.assertEqual(state["steps"]["s1"]["status"], "passed")
            self.assertIsNone(state.get("busy"))
        finally:
            settings.ROOT = old_root


if __name__ == "__main__":
    unittest.main(verbosity=2)
