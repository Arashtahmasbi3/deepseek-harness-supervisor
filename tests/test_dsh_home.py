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

from supervisor import dsh_home  # noqa: E402


def _project(tmp: Path) -> SimpleNamespace:
    project_dir = tmp / "projects" / "p"
    workspace = project_dir / "workspace"
    state = project_dir / "state"
    workspace.mkdir(parents=True)
    state.mkdir(parents=True)
    return SimpleNamespace(name="p", dir=project_dir, workspace=workspace, state_dir=state)


def _source(tmp: Path) -> Path:
    home = tmp / "source-home"
    (home / "profiles").mkdir(parents=True)
    (home / "profiles" / "web.yml").write_text("profile: web\n", encoding="utf-8")
    (home / ".credentials.yaml").write_text("token: super-secret\n", encoding="utf-8")
    return home


class TestDshHome(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="dsh-home-"))
        self.project = _project(self.tmp)
        self.source = _source(self.tmp)
        self.local = self.tmp / "localappdata"
        self.local.mkdir()
        self.env = mock.patch.dict(os.environ, {"LOCALAPPDATA": str(self.local)})
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def test_provision_keeps_credentials_outside_project(self):
        result = dsh_home.provision(self.project, source_home=str(self.source))
        home = Path(result["home"])
        self.assertTrue(str(home).startswith(str(self.local)))
        self.assertTrue((home / ".credentials.yaml").is_file())
        self.assertTrue(result["credentials_present"])
        manifest = json.loads((home / "storages" / "workspace.json").read_text(encoding="utf-8"))
        paths = [w["path"] for w in manifest["tables"]["workspaces"].values()]
        self.assertEqual(paths, [str(self.project.workspace.resolve())])
        project_text = "\n".join(
            path.read_text(encoding="utf-8", errors="replace")
            for path in self.project.dir.rglob("*") if path.is_file()
        )
        self.assertNotIn("super-secret", project_text)

    def test_provision_is_idempotent_and_rejects_shared_home(self):
        first = dsh_home.provision(self.project, source_home=str(self.source))
        second = dsh_home.provision(self.project, source_home=str(self.source))
        self.assertEqual(first["home"], second["home"])
        with self.assertRaises(dsh_home.DshHomeError):
            dsh_home.provision(self.project, source_home=first["home"], force=True)

    def test_stop_does_not_touch_unowned_process(self):
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        registry_path = self.tmp / "processes.json"
        try:
            result = dsh_home.stop(self.project, registry_path=registry_path)
            self.assertFalse(result["stopped"])
            self.assertIsNone(child.poll())
        finally:
            child.kill()
            child.wait(timeout=10)

    def test_start_uses_project_home_and_workspace(self):
        class FakeProc:
            pid = 4242
            args = ["dsh", "web"]

            def poll(self):
                return None

        with mock.patch.object(dsh_home, "_dsh_executable", return_value="dsh"), \
             mock.patch.object(dsh_home, "MAX_WAIT_S", 0.1), \
             mock.patch.object(dsh_home.subprocess, "Popen", return_value=FakeProc()) as popen:
            result = dsh_home.start(
                self.project, port=8799, source_home=str(self.source),
                registry_path=self.tmp / "processes.json",
            )
        self.assertTrue(result["started"])
        kwargs = popen.call_args.kwargs
        self.assertEqual(kwargs["cwd"], str(self.project.workspace))
        self.assertEqual(kwargs["env"]["DSH_HOME"], result["home"])
        self.assertIn("web", popen.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
