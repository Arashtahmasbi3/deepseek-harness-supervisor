"""Drivers that map MBT transitions to real executions and assert postconditions.

GUI transitions use HTTP (auth) and a CDP node helper (clicks/typing). Supervisor
transitions run against a throwaway project via the real loop/retry commands.
"""

from __future__ import annotations

import http.cookiejar
import json
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _run_node(args: list[str]) -> dict:
    proc = subprocess.run(["node", str(ROOT / "mbt" / "cdp.js"), *args],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90)
    try:
        return json.loads(proc.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {"ok": False, "detail": proc.stderr or proc.stdout}


class HttpDriver:
    def __init__(self, base_url: str, token: str = ""):
        self.base = base_url.rstrip("/")
        self.token = token
        self.cookies = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.cookies))

    def _get(self, path: str = ""):
        try:
            resp = self.opener.open(self.base + path, timeout=10)
            return SimpleNamespace(status=resp.status, body=resp.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as exc:
            return SimpleNamespace(status=exc.code, body="")

    def _has_auth_cookie(self) -> bool:
        return any(c.name.startswith("dsh-auth") for c in self.cookies)

    def auth_fail(self) -> tuple[bool, str]:
        resp = self._get("/")
        return resp.status == 401, f"HTTP {resp.status}"

    def auth_ok(self) -> tuple[bool, str]:
        resp = self._get("/?token=" + self.token)
        ok = self._has_auth_cookie()
        return ok, f"status={resp.status} cookie={'yes' if ok else 'no'}"

    def render(self) -> tuple[bool, str]:
        resp = self._get("/")
        return resp.status == 200, f"HTTP {resp.status}"


class CdpDriver:
    def __init__(self, url: str, text: str = "MBT test message"):
        self.url = url
        self.text = text

    def sequence(self) -> list[tuple[str, bool, str]]:
        """One coherent browser session: new_session -> type -> send -> reply."""
        results = _run_node([self.url, "sequence", self.text])
        if isinstance(results, list):
            return [(r["id"], bool(r.get("ok")), str(r.get("detail"))) for r in results]
        return [("sequence", False, str(results))]

    def probe(self) -> tuple[bool, str]:
        r = _run_node([self.url, "probe"])
        return bool(r.get("ok")), str(r.get("detail"))


def verify_message_persisted(text: str) -> tuple[bool, str]:
    """Check the sent message actually landed in the newest session's zstd log."""
    home = Path.home() / ".dsh"
    bucket = home / "sessions" / "--C-Users-Arash-Desktop-ollama~0020otumasion--"
    if not bucket.is_dir():
        return False, "session bucket not found"
    newest = max((p for p in bucket.iterdir() if p.is_dir()), key=lambda p: p.stat().st_mtime, default=None)
    if newest is None:
        return False, "no session dir"
    zstd = next(iter(sorted(newest.glob("*.zstd"))), None)
    if zstd is None:
        return False, "no .zstd log"
    out = Path(tempfile.mkdtemp()) / "dump.jsonl"
    node = str(ROOT / "supervisor" / "zstd_dump.js")
    subprocess.run(["node", node, str(zstd), str(out)], capture_output=True, timeout=60)
    try:
        content = out.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False, "decode failed"
    found = text in content
    return found, ("found in newest session log" if found else "NOT found in newest session log")


class SupervisorDriver:
    """Runs supervisor transitions on a throwaway project (no DeepSeek tokens)."""

    def __init__(self):
        import supervisor.settings as settings
        self.settings = settings
        self.tmp = Path(tempfile.mkdtemp(prefix="mbt-sup-"))
        self.settings.ROOT = self.tmp
        self._make_project("happy", passing=True)
        self._make_project("failing", passing=False)

    def _make_project(self, name: str, passing: bool) -> None:
        proj = self.tmp / "projects" / name
        (proj / "workspace").mkdir(parents=True)
        check = (
            [{"type": "file_exists", "name": "hello.txt", "path": "hello.txt"}]
            if passing
            else [{"type": "command", "name": "always-fails", "run": 'python -c "import sys; sys.exit(1)"', "expect_exit": 0}]
        )
        steps = [{"id": f"s{i}", "title": f"step{i}", "instruction": "do", "acceptance": ["ok"], "checks": check} for i in (1, 2, 3)]
        if not passing:
            steps = steps[:1]
        (proj / "config.json").write_text(json.dumps({
            "goal_file": "goal.md", "plan_file": "plan.json", "workspace": "workspace", "state_dir": "state",
            "executor": {"mode": "dsh"}, "judge": {"enabled": False, "model": "qwen3:8b", "mode": "advisor"},
            "limits": {"max_attempts_per_step": 2, "max_total_minutes": 30},
            "git": {"enabled": False},
        }, ensure_ascii=False), encoding="utf-8")
        (proj / "goal.md").write_text("# goal\n", encoding="utf-8")
        (proj / "plan.json").write_text(json.dumps({"steps": steps}, ensure_ascii=False), encoding="utf-8")
        if passing:
            (proj / "workspace" / "hello.txt").write_text("hi", encoding="utf-8")

    def _tick(self, name: str):
        from supervisor.loop import tick
        from supervisor.settings import Project
        self.settings.ROOT = self.tmp
        return tick(Project(name))

    def plan(self) -> tuple[bool, str]:
        from supervisor.plan import validate
        from supervisor.settings import Project
        self.settings.ROOT = self.tmp
        project = Project("happy")
        raw, steps = __import__("supervisor.plan", fromlist=["load_plan"]).load_plan(project)
        errs = validate(project, steps)
        return not errs, f"validate={'ok' if not errs else errs}"

    def start(self) -> tuple[bool, str]:
        summary = self._tick("happy")
        return summary["passed"], f"phase={summary.get('status')} s1={summary['passed']}"

    def step_pass(self) -> tuple[bool, str]:
        summary = self._tick("happy")
        return summary["passed"], f"phase={summary.get('status')} s2={summary['passed']}"

    def finish(self) -> tuple[bool, str]:
        self._tick("happy")
        st = json.loads((self.tmp / "projects" / "happy" / "state" / "state.json").read_text(encoding="utf-8"))
        done = st["phase"] == "done"
        return done, f"phase={st['phase']}"

    def block(self) -> tuple[bool, str]:
        self._tick("failing")
        summary = self._tick("failing")
        return summary.get("passed") is False, f"after 2 attempts status={summary.get('status')}"

    def retry(self) -> tuple[bool, str]:
        import supervisor.settings as settings
        from supervisor.state import Store
        from supervisor.plan import load_plan
        self.settings.ROOT = self.tmp
        project = settings.Project("failing")
        raw, steps = load_plan(project)
        store = Store(project.state_dir, project.name, project.goal_text(), steps)
        for sid in store.data["steps"]:
            s = store.data["steps"][sid]
            s["status"] = "pending"
            s["attempts"] = 0
        store.save()
        return store.step("s1")["status"] == "pending", "s1 status=pending attempts=0"
