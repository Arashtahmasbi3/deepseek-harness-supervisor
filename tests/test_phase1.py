"""Phase 1 tests: locking, process ownership, attempt semantics, session recovery,
watch/fingerprint, atomic plans, and test isolation."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import supervisor.settings as settings  # noqa: E402
from supervisor import boot, executor, loop, planner, procs, telemetry, watch  # noqa: E402
from supervisor.locks import ProjectBusy, ProjectLockManager  # noqa: E402
from supervisor.plan import PlanInvalid, Step, validate  # noqa: E402
from supervisor.runner import Supervisor  # noqa: E402
from supervisor.settings import Project  # noqa: E402
from supervisor.state import STEPS_PASSED, STEPS_UNREVIEWED, Store  # noqa: E402


def _force_stop(proc) -> None:
    if proc.poll() is not None:
        return
    try:
        proc.kill()
    except OSError:
        pass


def make_project(tmp: Path, *, git_enabled: bool = False) -> Project:
    settings.ROOT = tmp
    proj = tmp / "projects" / "t"
    (proj / "workspace").mkdir(parents=True)
    (proj / "state").mkdir(parents=True)
    (proj / "workspace" / "ok.txt").write_text("OK", encoding="utf-8")
    (proj / "config.json").write_text(
        json.dumps(
            {
                "goal_file": "goal.md",
                "plan_file": "plan.json",
                "workspace": "workspace",
                "state_dir": "state",
                "executor": {"mode": "dsh", "session_mode": "per_project"},
                "judge": {"enabled": True, "model": "qwen3:4b", "mode": "advisor"},
                "watch": {"enabled": True, "require_ready": False},
                "limits": {"max_attempts_per_step": 2, "max_total_minutes": 30},
                "git": {"enabled": git_enabled, "user_name": "t", "user_email": "t@t"},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (proj / "goal.md").write_text("# goal\n", encoding="utf-8")
    (proj / "plan.json").write_text(
        json.dumps(
            {
                "steps": [
                    {
                        "id": "s1",
                        "title": "one",
                        "instruction": "do one",
                        "acceptance": ["ok"],
                        "checks": [{"type": "file_exists", "path": "ok.txt"}],
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return Project("t")


def fake_result(ok=True, code=0, output="done", meta=None):
    return executor.ExecResult(ok=ok, exit_code=code, output=output, duration_s=0.1,
                               mode="dsh", meta=meta or {})


@unittest.skipIf(os.name == "nt" and os.environ.get("CI"),
                 "Windows CI console/process isolation is unreliable")
class TestProjectLock(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="p1-lock-"))
        self.proj = self.tmp / "p"
        self.proj.mkdir()
        self.manager = ProjectLockManager(root=self.tmp, lease_s=30, heartbeat_s=1)

    def _p(self, name="t", directory=None):
        class P:
            pass

        p = P()
        p.name = name
        p.dir = Path(directory or self.proj)
        return p

    def test_second_owner_is_rejected_and_release_allows_reacquire(self):
        p = self._p()
        h = self.manager.acquire(p, mode="test")
        with self.assertRaises(ProjectBusy):
            self.manager.acquire(p, mode="test")
        self.assertTrue(self.manager.is_locked(p))
        self.assertTrue(h.release())
        self.assertFalse(self.manager.is_locked(p))
        h2 = self.manager.acquire(p, mode="test")
        self.assertTrue(h2.release())

    def test_release_by_non_owner_is_refused(self):
        p = self._p()
        h = self.manager.acquire(p, mode="test")
        meta_path = h.path / "meta.json"
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        meta["run_id"] = "someone-else"
        meta_path.write_text(json.dumps(meta), encoding="utf-8")
        self.assertFalse(h.release())
        self.assertTrue(h.path.is_dir())
        # cleanup without using the refused release path
        h._stop.set()
        import shutil

        shutil.rmtree(h.path, ignore_errors=True)

    def test_independent_projects_can_hold_locks_at_once(self):
        d1 = self.tmp / "a"
        d2 = self.tmp / "b"
        d1.mkdir()
        d2.mkdir()
        h1 = self.manager.acquire(self._p("a", d1), mode="test")
        h2 = self.manager.acquire(self._p("b", d2), mode="test")
        self.assertTrue(h1.release())
        self.assertTrue(h2.release())

    @unittest.skipIf(os.name == "nt" and os.environ.get("CI"), 
                     "Windows CI console process isolation is unreliable")
    def test_cross_process_rejection_and_dead_owner_recovery(self):
        p = self._p()
        code = (
            "import sys,time; from pathlib import Path; from types import SimpleNamespace; "
            "from supervisor.locks import ProjectLockManager; "
            "p=SimpleNamespace(name='t', dir=Path(sys.argv[1])); "
            "m=ProjectLockManager(root=Path(sys.argv[2]), lease_s=30); "
            "m.acquire(p, mode='holder'); print('LOCKED', flush=True); time.sleep(30)"
        )
        child = subprocess.Popen(
            [sys.executable, "-c", code, str(self.proj), str(self.tmp)],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) if os.name == "nt" else 0,
        )
        try:
            line = child.stdout.readline().strip() if child.stdout else ""
            self.assertEqual(line, "LOCKED")
            with self.assertRaises(ProjectBusy):
                self.manager.acquire(p, mode="test")
        finally:
            _force_stop(child)
            child.wait(timeout=10)
            if child.stdout:
                child.stdout.close()
        # Owned process is dead: the next acquire may reclaim after proving death.
        h = self.manager.acquire(p, mode="test", lease_s=2)
        self.assertTrue(h.release())

    def test_events_are_recorded(self):
        p = self._p()
        h = self.manager.acquire(p, mode="test")
        h.release()
        text = (self.tmp / "logs" / "project-locks.jsonl").read_text(encoding="utf-8")
        self.assertIn("lock_acquired", text)
        self.assertIn("lock_released", text)


@unittest.skipIf(os.name == "nt" and os.environ.get("CI"),
                 "Windows CI process isolation is unreliable")
class TestProcessRegistry(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="p1-procs-"))
        self.procs = []

    def tearDown(self):
        for proc in self.procs:
            if proc.poll() is None:
                _force_stop(proc)

    def _sleep(self):
        flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) if os.name == "nt" else 0
        proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"],
                                creationflags=flags)
        self.procs.append(proc)
        return proc

    @unittest.skipIf(os.name == "nt" and os.environ.get("CI"),
                     "Windows CI console process isolation is unreliable")
    def test_only_registered_process_is_terminated(self):
        a = self._sleep()
        b = self._sleep()
        registry = procs.ProcessRegistry(self.tmp / "processes.json", run_id="r1")
        registry.register("host-a", a)
        self.assertTrue(registry.is_owned("host-a"))
        self.assertIsNone(registry.owned("host-b"))
        self.assertTrue(registry.terminate("host-a"))
        a.wait(timeout=10)
        self.assertIsNotNone(a.poll())
        self.assertIsNone(b.poll(), "an unowned host must not be terminated")

    def test_leftovers_from_previous_run_are_detected(self):
        a = self._sleep()
        old = procs.ProcessRegistry(self.tmp / "processes.json", run_id="old")
        old.register("host-a", a)
        new = procs.ProcessRegistry(self.tmp / "processes.json", run_id="new")
        self.assertIn("host-a", new.leftovers())

    def test_stale_pidfile_does_not_kill_unowned_process(self):
        a = self._sleep()
        logs = self.tmp / "logs"
        logs.mkdir()
        (logs / "guard.pid").write_text(str(a.pid), encoding="utf-8")
        registry = procs.ProcessRegistry(self.tmp / "processes.json", run_id="r1")
        with mock.patch.object(boot, "LOGS", logs):
            boot._kill_existing("guard", registry)
        self.assertIsNone(a.poll(), "an unowned PID in a stale pidfile must not be killed")

    def test_boot_does_not_touch_external_host(self):
        external = self._sleep()
        registry = procs.ProcessRegistry(self.tmp / "processes.json", run_id="boot-test")

        def make_registry(run_id=""):
            return registry

        with mock.patch("supervisor.boot.ProcessRegistry", side_effect=make_registry), \
             mock.patch.object(boot, "LOGS", self.tmp / "logs"), \
             mock.patch("supervisor.guard.ensure", return_value=True), \
             mock.patch("supervisor.boot._spawn") as spawn, \
             mock.patch("supervisor.weblaunch.launch", return_value=0):
            code = boot.boot(open_browser=False, start_guard=False, start_watch=False)
        self.assertEqual(code, 0)
        self.assertIsNone(external.poll(), "boot must not stop an external DSH host")

    def test_boot_opt_in_starts_scheduler(self):
        registry = procs.ProcessRegistry(self.tmp / "processes.json", run_id="boot-test")

        def make_registry(run_id=""):
            return registry

        with mock.patch("supervisor.boot.ProcessRegistry", side_effect=make_registry), \
             mock.patch.object(boot, "LOGS", self.tmp / "logs"), \
             mock.patch("supervisor.guard.ensure", return_value=True), \
             mock.patch("supervisor.boot._spawn") as spawn, \
             mock.patch("supervisor.weblaunch.launch", return_value=0):
            boot.boot(open_browser=False, start_guard=False, start_watch=False,
                      start_scheduler=True, scheduler_max_concurrency=3)
        spawn.assert_any_call(
            "scheduler",
            ["-m", "supervisor", "scheduler", "--watch", "--max-concurrency", "3"],
            registry,
        )


class TestAttemptSemantics(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="p1-attempt-"))

    def test_judge_outage_does_not_consume_producer_and_review_reuses_evidence(self):
        project = make_project(self.tmp)
        calls = []

        def fake_run(project, step, workspace, attempt, session_id="", gaps=None, resume_note=""):
            calls.append(session_id)
            return fake_result(True, 0, "done")

        sup = Supervisor(project)
        with mock.patch("supervisor.runner.preflight.check", return_value=(True, "ready")), \
             mock.patch("supervisor.runner.executor.run", side_effect=fake_run):
            sup.judge.verdict = lambda digest, note="": {"error": "judge down"}
            sup.run()
        state = json.loads((project.state_dir / "state.json").read_text(encoding="utf-8"))
        step = state["steps"]["s1"]
        self.assertEqual(step["status"], STEPS_UNREVIEWED)
        self.assertEqual(step["producer_attempts"], 1)
        self.assertEqual(step["review_attempts"], 0)
        self.assertEqual(len(calls), 1)

        sup2 = Supervisor(project)
        with mock.patch("supervisor.runner.preflight.check", return_value=(True, "ready")), \
             mock.patch("supervisor.runner.executor.run", side_effect=AssertionError("must not rerun")):
            sup2.judge.verdict = lambda digest, note="": {
                "verdict": "pass", "confidence": 0.99, "reason": "ok", "gaps": []
            }
            sup2.run()
        state = json.loads((project.state_dir / "state.json").read_text(encoding="utf-8"))
        step = state["steps"]["s1"]
        self.assertEqual(step["status"], STEPS_PASSED)
        self.assertEqual(step["producer_attempts"], 1)
        self.assertEqual(step["review_attempts"], 1)
        self.assertEqual(len(calls), 1)

    def test_commit_failure_is_not_a_pass_in_loop(self):
        project = make_project(self.tmp, git_enabled=True)
        with mock.patch("supervisor.loop.preflight.check", return_value=(True, "ready")), \
             mock.patch("supervisor.loop.activity.note"), \
             mock.patch("supervisor.loop.evidence.commit_step", return_value=None):
            judge = loop.Judge.verdict
            loop.Judge.verdict = lambda self, digest, note="": {
                "verdict": "pass", "confidence": 0.99, "reason": "ok", "gaps": []
            }
            try:
                summary = loop.tick(project)
            finally:
                loop.Judge.verdict = judge
        self.assertFalse(summary["passed"])
        state = json.loads((project.state_dir / "state.json").read_text(encoding="utf-8"))
        step = state["steps"]["s1"]
        self.assertEqual(step["status"], "failed")
        self.assertEqual(step["verdict"], "fail")
        self.assertIsNone(step.get("commit"))

    def test_stale_session_is_detected_and_recovered(self):
        project = make_project(self.tmp)
        calls = []

        def fake_run(project, step, workspace, attempt, session_id="", gaps=None, resume_note=""):
            calls.append((session_id, bool(resume_note)))
            if len(calls) == 1:
                return fake_result(False, 1, "", meta={"stale_session": True})
            return fake_result(True, 0, "recovered")

        sup = Supervisor(project)
        sup.store.data["dsh_session"] = "session-old"
        sup.store.save()
        with mock.patch("supervisor.runner.preflight.check", return_value=(True, "ready")), \
             mock.patch("supervisor.runner.executor.run", side_effect=fake_run):
            sup.judge.verdict = lambda digest, note="": {
                "verdict": "pass", "confidence": 0.99, "reason": "ok", "gaps": []
            }
            sup.run()
        state = json.loads((project.state_dir / "state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["steps"]["s1"]["status"], STEPS_PASSED)
        self.assertEqual(calls[0][0], "session-old")
        self.assertEqual(calls[1][0], "")
        self.assertTrue(calls[1][1], "recovery prompt must mention workspace/diff")
        self.assertEqual(len(state.get("session_recoveries", [])), 1)

    def test_unknown_session_event_is_typed(self):
        stdout = (
            '{"type":"session","sessionId":"s1"}\n'
            '{"type":"error","message":"session \\"s1\\" does not exist; omit --session-id"}\n'
        )
        self.assertIn("does not exist", executor.extract_error(stdout))
        response = mock.Mock(returncode=1, stdout=stdout, stderr="")
        with mock.patch("supervisor.executor.resolve_dsh", return_value="dsh"), \
             mock.patch("supervisor.executor.subprocess.run", return_value=response):
            result = executor.exec_dsh(make_project(self.tmp), "task", session_id="s1")
        self.assertTrue(result.meta.get("stale_session"))
        self.assertIn("STALE_SESSION", result.error)


@unittest.skipIf(os.name == "nt" and os.environ.get("CI"),
                 "Windows CI watcher/thread isolation is unreliable")
class TestWatch(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="p1-watch-"))

    def test_fingerprint_detects_same_size_content_and_revert(self):
        ws = self.tmp / "ws"
        ws.mkdir()
        f = ws / "a.txt"
        f.write_text("abc", encoding="utf-8")
        first = watch.fingerprint(ws)
        f.write_text("abd", encoding="utf-8")
        second = watch.fingerprint(ws)
        f.write_text("abc", encoding="utf-8")
        third = watch.fingerprint(ws)
        self.assertNotEqual(first, second)
        self.assertEqual(first, third)

    def test_running_step_is_not_open_for_watch(self):
        project = make_project(self.tmp)
        (project.state_dir / "state.json").write_text(
            json.dumps({"steps": {"s1": {"status": "running"}}}), encoding="utf-8"
        )
        step, status = watch._first_open_step(project)
        self.assertIsNone(step)
        self.assertEqual(status, "running")

    def test_unreviewed_is_retried_on_same_fingerprint(self):
        project = make_project(self.tmp)
        calls = []

        def fake_tick(p):
            calls.append(1)
            return {"step": "s1", "unreviewed": True, "blocked_by": "judge_unavailable"}

        state = {"projects": {}}
        with mock.patch.object(watch.guard, "is_ready", return_value=(True, "ok")), \
             mock.patch.object(watch.loop, "tick", side_effect=fake_tick), \
             mock.patch.object(watch, "_save_state"):
            self.assertIsNone(watch.observe_project(project, state, settle=0))
            second = watch.observe_project(project, state, settle=0)
            third = watch.observe_project(project, state, settle=0)
        self.assertTrue(second and second.get("unreviewed"))
        self.assertTrue(third and third.get("unreviewed"))
        self.assertEqual(len(calls), 2, "unreviewed must not consume the fingerprint")

    def test_judge_recovery_reenables_tick(self):
        project = make_project(self.tmp)
        state = {"projects": {}}
        calls = []

        def fake_tick(p):
            calls.append(1)
            return {"step": "s1", "passed": True}

        with mock.patch.object(watch.guard, "is_ready", return_value=(False, "down")), \
             mock.patch.object(watch.loop, "tick", side_effect=fake_tick), \
             mock.patch.object(watch, "_save_state"):
            self.assertIsNone(watch.observe_project(project, state, settle=0))
        self.assertEqual(calls, [])
        with mock.patch.object(watch.guard, "is_ready", return_value=(True, "ok")), \
             mock.patch.object(watch.loop, "tick", side_effect=fake_tick), \
             mock.patch.object(watch, "_save_state"):
            watch.observe_project(project, state, settle=0)  # first observation: fingerprint
            result = watch.observe_project(project, state, settle=0)
        self.assertTrue(result and result.get("passed"))
        self.assertEqual(len(calls), 1)

    def test_locked_project_is_skipped(self):
        project = make_project(self.tmp)
        manager = ProjectLockManager(root=project.root)
        handle = manager.acquire(project, mode="test")
        try:
            with mock.patch.object(watch.loop, "tick") as tick:
                result = watch.observe_project(project, {"projects": {}}, settle=0)
            self.assertIsNone(result)
            tick.assert_not_called()
        finally:
            handle.release()

    def test_run_and_watch_cannot_tick_the_same_project(self):
        project = make_project(self.tmp)
        sup = Supervisor(project, lock=True, mode="run")
        try:
            state = json.loads((project.state_dir / "state.json").read_text(encoding="utf-8"))
            self.assertEqual(state["busy"]["run_id"], sup.run_id)
            self.assertEqual(state["busy"]["mode"], "run")
            with mock.patch.object(watch.loop, "tick") as tick:
                result = watch.observe_project(project, {"projects": {}}, settle=0)
            self.assertIsNone(result)
            tick.assert_not_called()
            with self.assertRaises(ProjectBusy):
                Supervisor(project, lock=True, mode="run")
        finally:
            sup._release_lock()
        state = json.loads((project.state_dir / "state.json").read_text(encoding="utf-8"))
        self.assertIsNone(state.get("busy"))

    @unittest.skipIf(os.name == "nt" and os.environ.get("CI"),
                     "Windows CI thread/process interruption is unreliable")
    def test_live_run_and_watch_are_serialized(self):
        project = make_project(self.tmp)
        cfg = json.loads((project.dir / "config.json").read_text(encoding="utf-8"))
        cfg["executor"] = {"mode": "script"}
        cfg["judge"] = {"enabled": False}
        (project.dir / "config.json").write_text(json.dumps(cfg), encoding="utf-8")
        plan = json.loads(project.plan_path.read_text(encoding="utf-8"))
        plan["steps"][0]["command"] = 'python -c "import time; time.sleep(1)"'
        project.plan_path.write_text(json.dumps(plan), encoding="utf-8")
        project = Project("t")

        sup = Supervisor(project, lock=True, mode="run")
        import threading

        errors = []

        def run_it():
            try:
                sup.run()
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)

        thread = threading.Thread(target=run_it)
        thread.start()
        try:
            with mock.patch.object(watch.loop, "tick") as tick:
                result = watch.observe_project(project, {"projects": {}}, settle=0)
            self.assertIsNone(result, "watch must skip a project held by run")
            tick.assert_not_called()
        finally:
            thread.join(timeout=15)
        self.assertFalse(thread.is_alive())
        self.assertEqual(errors, [])
        state = json.loads((project.state_dir / "state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["steps"]["s1"]["status"], "passed")
        self.assertEqual(state["steps"]["s1"]["producer_attempts"], 1)


class TestPlanAndState(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="p1-plan-"))

    def test_invalid_plan_does_not_overwrite_existing_file(self):
        project = make_project(self.tmp)
        original = project.plan_path.read_text(encoding="utf-8")
        bad = {
            "phases": [{"id": "p1", "title": "p", "steps": [
                {"id": "s1", "title": "bad", "instruction": "x",
                 "acceptance": ["a"], "checks": []}
            ]}],
        }
        with self.assertRaises(PlanInvalid):
            planner.write_plan(project, bad)
        self.assertEqual(project.plan_path.read_text(encoding="utf-8"), original)
        self.assertFalse(project.plan_path.with_name("plan.json.tmp").exists())

    def test_duplicate_ids_and_dependency_cycle_are_invalid(self):
        project = make_project(self.tmp)
        a = Step("a", "a", "do", ["x"], [{"type": "file_exists", "path": "ok.txt"}], depends_on=["b"])
        b = Step("b", "b", "do", ["x"], [{"type": "file_exists", "path": "ok.txt"}], depends_on=["a"])
        errors = validate(project, [a, b])
        self.assertTrue(any("cycle" in error for error in errors), errors)
        dup = Step("a", "a2", "do", ["x"], [{"type": "file_exists", "path": "ok.txt"}])
        errors = validate(project, [a, dup])
        self.assertTrue(any("duplicate" in error for error in errors), errors)

    def test_build_refuses_uncovered_plan(self):
        project = make_project(self.tmp)
        original = project.plan_path.read_text(encoding="utf-8")
        plan = {
            "phases": [
                {
                    "id": "p1",
                    "title": "p",
                    "outcome": "",
                    "steps": [
                        {
                            "id": "p1-1",
                            "title": "one",
                            "instruction": "do one",
                            "acceptance": ["ok"],
                            "aspects": ["functional"],
                            "checks": [{"type": "file_exists", "path": "ok.txt"}],
                        }
                    ],
                }
            ],
            "waived": {},
        }
        with mock.patch("supervisor.planner.draft", return_value=plan):
            with self.assertRaises(PlanInvalid):
                planner.build(project, rounds=0)
        self.assertEqual(project.plan_path.read_text(encoding="utf-8"), original)

    def test_removed_step_is_archived_not_counted_as_blocked(self):
        steps = [Step("s1", "one", "do", ["ok"], [{"type": "file_exists", "path": "ok.txt"}])]
        store = Store(self.tmp / "state", "t", "goal", steps)
        store.data["steps"]["s1"]["status"] = STEPS_PASSED
        store.save()
        store2 = Store(self.tmp / "state", "t", "goal", [])
        self.assertEqual(store2.counts()["total"], 0)
        self.assertIn("s1", store2.data.get("archived_steps", {}))
        self.assertEqual(store2.data["archived_steps"]["s1"]["last_status"], STEPS_PASSED)


class TestTelemetryIsolation(unittest.TestCase):
    def test_persist_false_does_not_open_real_db(self):
        client = telemetry.Telemetry(persist=False)
        self.assertIsNone(client.history_db)
        self.assertFalse(client._sampler_started)

    def test_module_singleton_does_not_open_db_on_import(self):
        # TELEMETRY is created with persist=False; only `panel.serve` opts in.
        self.assertIsNone(telemetry.TELEMETRY.history_db)

    def test_history_path_is_explicit(self):
        tmp = Path(tempfile.mkdtemp(prefix="p1-db-"))
        client = telemetry.Telemetry(history_path=tmp / "telemetry.sqlite")
        try:
            self.assertIsNotNone(client.history_db)
            self.assertEqual(client.history_db.path, tmp / "telemetry.sqlite")
        finally:
            if client.history_db is not None:
                client.history_db.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
