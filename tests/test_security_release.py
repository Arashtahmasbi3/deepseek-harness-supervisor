"""Phase 8 tests: allowlist, secret scrub, release branch/commit and gates."""
from __future__ import annotations

import json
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

from supervisor import security  # noqa: E402
from supervisor.release import ReleaseError, ReleaseManager  # noqa: E402
from supervisor.settings import Project  # noqa: E402


class TestSecurity(unittest.TestCase):
    def test_allowlist_rejects_unknown_executable(self):
        with self.assertRaises(security.CommandDenied):
            security.validate_command("curl http://example.com")
        with self.assertRaises(security.CommandDenied):
            security.validate_command("git push origin main")
        # python is in the default allowlist; a custom allowlist proves the
        # mechanism independently of PATH.
        argv = security.validate_command("python -c \"print(1)\"", allowlist={"python"})
        self.assertEqual(argv[0], "python")

    def test_secret_scrub_and_path_guard(self):
        env = security.scrub_env({"PATH": "x", "DEEPSEEK_API_KEY": "k",
                                  "GITHUB_TOKEN": "secret", "AWS_SECRET_ACCESS_KEY": "s"})
        self.assertNotIn("DEEPSEEK_API_KEY", env)
        allowed = security.scrub_env({"PATH": "x", "DEEPSEEK_API_KEY": "k"},
                                     allow_secret=True)
        self.assertEqual(allowed["DEEPSEEK_API_KEY"], "k")
        self.assertNotIn("GITHUB_TOKEN", env)
        self.assertNotIn("AWS_SECRET_ACCESS_KEY", env)
        with self.assertRaises(security.CommandDenied):
            security.ensure_inside(Path("/tmp/ws"), "../escape")
        with self.assertRaises(security.CommandDenied):
            security.ensure_inside(Path("/tmp/ws"), ".env")

    def test_run_command_logs(self):
        root = Path(tempfile.mkdtemp(prefix="sec-"))
        log = root / "commands.jsonl"
        result = security.run_command(
            f"{sys.executable} -c \"print('ok')\"", cwd=root,
            timeout=30, log_path=log,
        )
        self.assertTrue(result.ok, result)
        self.assertIn("ok", result.output)
        self.assertIn("python", log.read_text(encoding="utf-8"))

    def test_importer_decode_scrubs_secret_env(self):
        from supervisor import importer

        session = Path(tempfile.mkdtemp(prefix="decode-")) / "session"
        session.mkdir()
        (session / "session.v4.jsonl.zstd").write_bytes(b"x")
        done = SimpleNamespace(returncode=0, stdout='{"frames": 1}\n', stderr="")
        with mock.patch.object(importer, "_node_executable", return_value=sys.executable), \
             mock.patch.object(importer.subprocess, "run", return_value=done) as run, \
             mock.patch.dict("os.environ", {"DEEPSEEK_API_KEY": "secret",
                                            "GITHUB_TOKEN": "secret2",
                                            "PATH": "x"}, clear=False):
            importer.decompress(session, session / "out.jsonl")
        env = run.call_args.kwargs["env"]
        self.assertNotIn("DEEPSEEK_API_KEY", env)
        self.assertNotIn("GITHUB_TOKEN", env)
        self.assertEqual(env["ELECTRON_RUN_AS_NODE"], "1")


class TestRelease(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="release-"))
        self.project_dir = self.root / "projects" / "rel"
        self.ws = self.project_dir / "workspace"
        self.ws.mkdir(parents=True)
        (self.project_dir / "state").mkdir()
        (self.ws / "app.py").write_text("x = 1\n", encoding="utf-8")
        (self.project_dir / "config.json").write_text(json.dumps({
            "git": {"enabled": True}, "judge": {"enabled": False},
            "executor": {"mode": "script"}, "tests": {"enabled": False},
        }), encoding="utf-8")
        (self.project_dir / "goal.md").write_text("# r\n", encoding="utf-8")
        (self.project_dir / "plan.json").write_text(json.dumps({"steps": []}), encoding="utf-8")
        for cmd in (["git", "init", "-q"], ["git", "config", "user.email", "r@example.invalid"],
                    ["git", "config", "user.name", "r"], ["git", "add", "-A"],
                    ["git", "commit", "-qm", "base"]):
            subprocess.run(cmd, cwd=self.ws, check=False)
        self.project = Project("rel", root=self.root)

    def test_branch_commit_and_no_auto_release(self):
        manager = ReleaseManager(self.project)
        prepared = manager.prepare("task-1", "rev-1")
        self.assertIn("supervisor/task-1-rev-1", prepared["branch"])
        (self.ws / "app.py").write_text("x = 2\n", encoding="utf-8")
        committed = manager.commit("fix app", "task-1", "rev-1",
                                   quality={"ok": True, "reason": "tests pass"})
        self.assertTrue(committed["commit"])
        log = manager.git("log", "-1", "--pretty=%B").stdout
        self.assertIn("Supervisor-Task: task-1", log)
        self.assertIn("Supervisor-Revision: rev-1", log)
        with self.assertRaises(ReleaseError):
            manager.push()
        with self.assertRaises(ReleaseError):
            manager.merge()
        with self.assertRaises(ReleaseError):
            manager.deploy()

    def test_commit_refused_without_quality_gate(self):
        manager = ReleaseManager(self.project)
        manager.prepare("task-1", "rev-1")
        (self.ws / "app.py").write_text("x = 3\n", encoding="utf-8")
        with self.assertRaises(ReleaseError):
            manager.commit("bad", "task-1", "rev-1", quality={"ok": False})

    def test_rollback_requires_approval(self):
        manager = ReleaseManager(self.project)
        prepared = manager.prepare("task-1", "rev-1")
        (self.ws / "app.py").write_text("x = 4\n", encoding="utf-8")
        manager.commit("fix", "task-1", "rev-1", quality={"ok": True})
        with self.assertRaises(ReleaseError):
            manager.rollback(prepared["release_id"])
        result = manager.rollback(prepared["release_id"], approved=True)
        self.assertTrue(result["ok"])
        self.assertEqual((self.ws / "app.py").read_text(encoding="utf-8").strip(), "x = 1")

    def test_publish_requires_exact_hash_and_is_audited(self):
        manager = ReleaseManager(self.project)
        sha = manager.git("rev-parse", "HEAD").stdout.strip()
        with self.assertRaises(ReleaseError):
            manager.publish_check(sha, approved=True, approved_commit="different")
        with self.assertRaisesRegex(ReleaseError, "explicit human approval"):
            manager.publish_check(sha, approved=False, approved_commit=sha)
        result = manager.publish_check(sha, approved=True, approved_commit=sha)
        self.assertTrue(result["ok"])
        self.assertFalse(result["pushed"])
        audit = self.project_dir / "state" / "release-approvals.jsonl"
        self.assertIn(sha, audit.read_text(encoding="utf-8"))

    def test_auto_push_merge_and_deploy_are_forbidden(self):
        manager = ReleaseManager(self.project)
        for method in (manager.push, manager.merge, manager.deploy):
            with self.assertRaises(ReleaseError):
                method()



if __name__ == "__main__":
    unittest.main(verbosity=2)
