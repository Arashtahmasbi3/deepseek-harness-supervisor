from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from supervisor import projects_api, session_binding  # noqa: E402


def _project(tmp: Path) -> SimpleNamespace:
    project_dir = tmp / "projects" / "p"
    workspace = project_dir / "workspace"
    state = project_dir / "state"
    workspace.mkdir(parents=True)
    state.mkdir(parents=True)
    (project_dir / "config.json").write_text("{}", encoding="utf-8")
    (state / "state.json").write_text('{"project":"p","steps":{}}', encoding="utf-8")
    return SimpleNamespace(name="p", dir=project_dir, workspace=workspace,
                           state_dir=state, plan_path=project_dir / "plan.json")


def _home(tmp: Path, session_id: str = "session-abc123") -> tuple[Path, Path]:
    home = tmp / "dsh-home"
    session = home / "sessions" / "--workspace--" / session_id
    session.mkdir(parents=True)
    (session / "session.v4.jsonl.zstd").write_bytes(b"fake-zstd")
    return home, session


class TestSessionBinding(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="session-bind-"))
        self.project = _project(self.tmp)
        self.home, self.session = _home(self.tmp)
        self.cwd_patch = mock.patch.object(
            session_binding, "_session_cwd",
            return_value=str(self.project.workspace),
        )
        self.cwd_patch.start()

    def tearDown(self):
        self.cwd_patch.stop()

    def test_bind_is_explicit_read_only_observer(self):
        binding = session_binding.bind(
            self.project, "session-abc123", dsh_home=str(self.home),
            workspace=str(self.project.workspace),
        )
        self.assertEqual(binding["session_id"], "session-abc123")
        self.assertEqual(binding["mode"], "observer")
        self.assertTrue(binding["read_only"])
        self.assertEqual(Path(binding["session_dir"]), self.session.resolve())
        stored = json.loads((self.project.state_dir / "session-binding.json").read_text())
        self.assertTrue(stored["read_only"])
        self.assertEqual(stored["profile"], "web")
        status = session_binding.status(self.project)
        self.assertTrue(status["bound"])
        self.assertEqual(status["session_id"], "session-abc123")

    def test_bind_rejects_missing_session_and_invalid_id(self):
        with self.assertRaises(session_binding.SessionBindingError):
            session_binding.bind(self.project, "session-missing", dsh_home=str(self.home))
        with self.assertRaises(session_binding.SessionBindingError):
            session_binding.bind(self.project, "../escape", dsh_home=str(self.home))

    def test_bind_rejects_workspace_that_does_not_match_session_cwd(self):
        other = self.tmp / "other-workspace"
        other.mkdir()
        with mock.patch.object(session_binding, "_session_cwd", return_value=str(other)):
            with self.assertRaises(session_binding.SessionBindingError):
                session_binding.bind(
                    self.project, "session-abc123", dsh_home=str(self.home),
                    workspace=str(self.project.workspace),
                )

    def test_bind_rejects_workspace_outside_project_even_if_it_matches_cwd(self):
        outside = self.tmp / "outside-workspace"
        outside.mkdir()
        with mock.patch.object(session_binding, "_session_cwd", return_value=str(outside)):
            with self.assertRaises(session_binding.SessionBindingError):
                session_binding.bind(
                    self.project, "session-abc123", dsh_home=str(self.home),
                    workspace=str(outside),
                )

    @unittest.skipUnless(os.name == "nt", "Windows case-insensitivity test")
    def test_workspace_case_variant_is_accepted_on_windows(self):
        with mock.patch.object(
            session_binding, "_session_cwd",
            return_value=str(self.project.workspace).upper(),
        ):
            binding = session_binding.bind(
                self.project, "session-abc123", dsh_home=str(self.home),
            )
        self.assertTrue(os.path.samefile(binding["workspace"], self.project.workspace))

    def test_binding_metadata_incomplete_is_rejected(self):
        binding = {
            "mode": "observer", "read_only": True,
            "session_id": "session-abc123", "session_dir": str(self.session),
        }
        (self.project.state_dir / "session-binding.json").write_text(
            json.dumps(binding), encoding="utf-8",
        )
        with self.assertRaisesRegex(session_binding.SessionBindingError, "incomplete"):
            session_binding.load(self.project)

    @unittest.skipUnless(os.name == "nt", "Windows junction test")
    def test_workspace_junction_alias_is_accepted(self):
        target = self.project.workspace
        alias = self.tmp / "workspace-alias"
        done = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(alias), str(target)],
            capture_output=True, text=True,
        )
        if done.returncode != 0:
            self.skipTest("junction creation unavailable: " + (done.stderr or done.stdout)[:120])
        self.project.workspace = alias
        with mock.patch.object(session_binding, "_session_cwd", return_value=str(target)):
            binding = session_binding.bind(
                self.project, "session-abc123", dsh_home=str(self.home),
            )
        self.assertEqual(Path(binding["workspace"]).resolve(), target.resolve())

    def test_observe_reads_transcript_without_dsh_adapter(self):
        session_binding.bind(self.project, "session-abc123", dsh_home=str(self.home),
                             workspace=str(self.project.workspace))
        with mock.patch.object(session_binding.importer, "decompress", return_value={"frames": 1}) as dec, \
             mock.patch.object(session_binding.importer, "extract", return_value=[{"role": "user", "text": "hi"}]) as ext, \
             mock.patch.object(session_binding.importer, "import_into", return_value={"messages": 1}) as imp, \
             mock.patch("supervisor.agent_adapters.DSHAdapter.start") as adapter_start:
            result = session_binding.observe_once(self.project)
        self.assertEqual(result["messages"], 1)
        self.assertEqual(result["last_error"], "")
        self.assertEqual(result["fingerprint"]["file"], "session.v4.jsonl.zstd")
        self.assertTrue(result["read_only"])
        dec.assert_called_once()
        ext.assert_called_once()
        imp.assert_called_once()
        adapter_start.assert_not_called()

    def test_bound_check_timeout_is_bounded(self):
        session_binding.bind(self.project, "session-abc123", dsh_home=str(self.home),
                             workspace=str(self.project.workspace))
        plan = {
            "steps": [{
                "id": "s1", "title": "Timeout check", "instruction": "Wait",
                "acceptance": ["bounded"],
                "checks": [{
                    "type": "command", "name": "sleep",
                    "run": "\"{PY}\" -c \"import time; time.sleep(10)\"",
                    "timeout_s": 0.2,
                }],
            }]
        }
        (self.project.dir / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
        started = __import__("time").monotonic()
        result = session_binding.check_bound_session(self.project)
        elapsed = __import__("time").monotonic() - started
        self.assertLess(elapsed, 5.0)
        self.assertTrue(result["failed"])
        self.assertIn("timeout", result["failed"][0]["detail"].lower())

    def test_observe_rejects_session_workspace_change(self):
        session_binding.bind(self.project, "session-abc123", dsh_home=str(self.home),
                             workspace=str(self.project.workspace))
        other = self.tmp / "other-workspace"
        other.mkdir()
        with mock.patch.object(session_binding, "_session_cwd", return_value=str(other)):
            result = session_binding.observe_once(self.project)
            with self.assertRaisesRegex(session_binding.SessionBindingError, "workspace changed"):
                session_binding.check_bound_session(self.project)
        self.assertIn("workspace changed", result["last_error"])
        self.assertEqual(result["messages"], 0)

    def test_project_view_uses_bound_session_when_state_has_none(self):
        session_binding.bind(self.project, "session-abc123", dsh_home=str(self.home),
                             workspace=str(self.project.workspace))
        with mock.patch.object(projects_api.dsh_usage, "read_usage_ex",
                               return_value={"available": False, "error": "no usage"}) as usage:
            view = projects_api.project_view("p", root=self.tmp)
        self.assertEqual(view["session"]["id"], "session-abc123")
        self.assertEqual(view["session_binding"]["mode"], "observer")
        self.assertTrue(view["session_binding"]["read_only"])
        self.assertEqual(view["session"]["binding"]["session_id"], "session-abc123")
        self.assertTrue(os.path.samefile(usage.call_args.kwargs["home"], self.home))

    def test_panel_api_exposes_mismatch_and_recovery(self):
        session_binding.bind(self.project, "session-abc123", dsh_home=str(self.home),
                             workspace=str(self.project.workspace))
        actual = self.tmp / "actual-workspace"
        actual.mkdir()
        session_binding.record_error(
            self.project,
            f"Session workspace does not match project workspace: {actual}",
            actual=str(actual),
        )
        view = projects_api.project_view("p", root=self.tmp)
        binding = view["session_binding"]
        self.assertEqual(binding["workspace_state"], "mismatch")
        self.assertEqual(Path(binding["actual_workspace"]), actual)
        self.assertTrue(os.path.samefile(binding["expected_workspace"], self.project.workspace))
        self.assertIn("Select the project workspace", binding["guidance"])
        session_binding.bind(self.project, "session-abc123", dsh_home=str(self.home),
                             workspace=str(self.project.workspace))
        recovered = projects_api.project_view("p", root=self.tmp)["session_binding"]
        self.assertEqual(recovered["workspace_state"], "ok")
        self.assertEqual(recovered["last_error"], "")

    def test_correction_suggestion_is_read_only_and_actionable(self):
        session_binding.bind(self.project, "session-abc123", dsh_home=str(self.home),
                             workspace=str(self.project.workspace))
        state = {
            "project": "p",
            "steps": {
                "s1": {
                    "id": "s1",
                    "title": "Fix add",
                    "status": "failed",
                    "gaps": ["add(2, 3) returned -1"],
                    "last_attempt": {
                        "reason": "acceptance failed",
                        "checks": [{"name": "tests pass", "ok": False,
                                    "detail": "exit=1"}],
                    },
                }
            },
        }
        (self.project.state_dir / "state.json").write_text(
            json.dumps(state), encoding="utf-8",
        )
        with mock.patch("supervisor.agent_adapters.DSHAdapter.start") as adapter_start:
            suggestion = session_binding.suggest_correction(self.project)
        self.assertTrue(suggestion["available"])
        self.assertIn("add(2, 3) returned -1", suggestion["message"])
        self.assertIn("tests pass", suggestion["message"])
        self.assertFalse(suggestion["write_allowed"])
        self.assertTrue(suggestion["read_only"])
        self.assertTrue((self.project.state_dir / "correction-suggestion.json").is_file())
        self.assertTrue((self.project.state_dir / "correction-suggestion.md").is_file())
        adapter_start.assert_not_called()
        self.assertEqual(
            projects_api.project_view("p", root=self.tmp)["correction_suggestion"]["step_id"],
            "s1",
        )

    def test_status_marks_old_observation_stale(self):
        session_binding.bind(self.project, "session-abc123", dsh_home=str(self.home),
                             workspace=str(self.project.workspace))
        (self.project.state_dir / "session-observer.json").write_text(
            json.dumps({"observed_at": "2000-01-01T00:00:00+00:00",
                        "messages": 2, "last_error": ""}),
            encoding="utf-8",
        )
        status = session_binding.status(self.project)
        self.assertTrue(status["bound"])
        self.assertTrue(status["stale"])
        self.assertGreater(status["observer_age_s"], 600)

    def test_corrupt_transcript_blocks_check_success(self):
        session_binding.bind(self.project, "session-abc123", dsh_home=str(self.home),
                             workspace=str(self.project.workspace))
        plan = {
            "steps": [{
                "id": "s1", "title": "Check file", "instruction": "Create needed.txt",
                "acceptance": ["needed.txt exists"],
                "checks": [{"type": "file_exists", "name": "needed file",
                            "path": "needed.txt"}],
            }]
        }
        (self.project.dir / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
        (self.project.workspace / "needed.txt").write_text("ok", encoding="utf-8")
        with mock.patch.object(session_binding, "_session_cwd", return_value=""):
            observed = session_binding.observe_once(self.project)
        self.assertIn("transcript/workspace cannot be verified", observed["last_error"])
        self.assertIn("repair or reopen", observed["last_error"])
        with self.assertRaisesRegex(session_binding.SessionBindingError, "transcript observation failed"):
            session_binding.check_bound_session(self.project)

    def test_bound_check_runs_against_session_workspace_and_feeds_suggestion(self):
        session_binding.bind(self.project, "session-abc123", dsh_home=str(self.home),
                             workspace=str(self.project.workspace))
        plan = {
            "steps": [{
                "id": "s1", "title": "Check file", "instruction": "Create needed.txt",
                "acceptance": ["needed.txt exists"],
                "checks": [{"type": "file_exists", "name": "needed file",
                            "path": "needed.txt"}],
            }]
        }
        (self.project.dir / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
        checked = session_binding.check_bound_session(self.project)
        self.assertEqual(checked["workspace"], str(self.project.workspace.resolve()))
        self.assertTrue(checked["failed"])
        self.assertEqual(checked["failed"][0]["name"], "needed file")
        suggestion = session_binding.suggest_correction(self.project)
        self.assertTrue(suggestion["available"])
        self.assertIn("needed file", suggestion["message"])
        self.assertFalse(suggestion["write_allowed"])



if __name__ == "__main__":
    unittest.main()
