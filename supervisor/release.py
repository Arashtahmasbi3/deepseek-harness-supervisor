"""Release control: task/revision branches, quality-gated commits, rollback.

Automatic push, merge and deploy are intentionally impossible here. They require
an explicit human-approved call outside this manager.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path


class ReleaseError(RuntimeError):
    pass


def _iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _slug(value: str) -> str:
    text = re.sub(r"[^A-Za-z0-9._-]+", "-", str(value or "")).strip("-")
    return text[:48] or "task"


@dataclass
class ReleaseRecord:
    release_id: str
    task_id: str
    revision_id: str
    branch: str
    base_commit: str
    commit: str = ""
    status: str = "prepared"
    quality: dict = field(default_factory=dict)
    created_at: str = ""
    updated_at: str = ""

    def __post_init__(self):
        self.created_at = self.created_at or _iso()
        self.updated_at = self.updated_at or self.created_at

    def to_dict(self) -> dict:
        return dict(self.__dict__)


class ReleaseManager:
    def __init__(self, project):
        self.project = project
        self.workspace = Path(project.workspace)
        self.state = Path(project.state_dir)
        self.path = self.state / "releases.json"
        self.data = self._load()

    def _load(self) -> dict:
        try:
            value = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            value = {}
        if not isinstance(value, dict) or not isinstance(value.get("releases"), dict):
            value = {"version": 1, "releases": {}}
        value.setdefault("releases", {})
        return value

    def _save(self) -> None:
        self.state.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)

    def git(self, *args, timeout: float = 60) -> subprocess.CompletedProcess:
        try:
            return subprocess.run(
                ["git", *args], cwd=str(self.workspace), capture_output=True,
                text=True, encoding="utf-8", errors="replace", timeout=timeout,
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return subprocess.CompletedProcess(["git", *args], -1, "", str(exc))

    def repo(self) -> bool:
        return self.git("rev-parse", "--is-inside-work-tree").stdout.strip() == "true"

    def branch(self) -> str:
        return self.git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip()

    def prepare(self, task_id: str, revision_id: str) -> dict:
        if not self.repo():
            raise ReleaseError("workspace is not a git repository")
        base = self.git("rev-parse", "HEAD").stdout.strip()
        branch = f"supervisor/{_slug(task_id)}-{_slug(revision_id)}"
        if branch == self.branch():
            return next((item for item in self.data["releases"].values()
                         if item.get("branch") == branch), {})
        created = self.git("checkout", "-B", branch)
        if created.returncode != 0:
            raise ReleaseError(created.stderr[-1000:] or "cannot create branch")
        record = ReleaseRecord(
            release_id="rel-" + uuid.uuid4().hex[:10],
            task_id=task_id, revision_id=revision_id,
            branch=branch, base_commit=base,
        )
        self.data["releases"][record.release_id] = record.to_dict()
        self._save()
        return record.to_dict()

    def quality_gate(self, step=None) -> dict:
        from . import intake
        from .test_orchestrator import TestOrchestrator

        block = intake.gate(self.project)
        if block:
            return {"ok": False, "reason": block, "checks": []}
        if step is None:
            return {"ok": False, "reason": "no step supplied; release commit requires tests", "checks": []}
        tests_cfg = self.project.section("tests")
        if not tests_cfg.get("enabled", False):
            return {"ok": False, "reason": "test orchestrator disabled; release commit refused", "checks": []}
        report = TestOrchestrator(self.project, step).run(files=None, regression=True)
        return {"ok": bool(report.get("ok")), "reason": "test orchestrator",
                "report": report}

    def commit(self, message: str, task_id: str, revision_id: str,
               quality: dict | None = None) -> dict:
        if not self.repo():
            raise ReleaseError("workspace is not a git repository")
        quality = quality or {}
        if not quality.get("ok"):
            raise ReleaseError("quality gate did not pass; commit refused")
        branch = self.branch()
        if branch in {"main", "master", "HEAD"}:
            raise ReleaseError("refusing to commit directly on main/master")
        added = self.git("add", "-A")
        if added.returncode != 0:
            raise ReleaseError(added.stderr[-1000:] or "git add failed")
        changed = self.git("diff", "--cached", "--name-only").stdout.strip()
        if not changed:
            raise ReleaseError("nothing staged for commit")
        full_message = (
            f"{str(message)[:1800]}\n\n"
            f"Supervisor-Task: {task_id}\n"
            f"Supervisor-Revision: {revision_id}\n"
        )
        commit = self.git("commit", "-m", full_message)
        if commit.returncode != 0:
            raise ReleaseError(commit.stderr[-1000:] or "git commit failed")
        sha = self.git("rev-parse", "HEAD").stdout.strip()
        record = next((item for item in self.data["releases"].values()
                       if item.get("branch") == branch), None)
        if record:
            record.update({"commit": sha, "status": "committed", "quality": quality,
                           "updated_at": _iso(), "message": str(message)[:500]})
            self._save()
        return {"release": record or {}, "commit": sha, "branch": branch,
                "files": changed.splitlines()}

    def rollback(self, release_id: str, *, approved: bool = False) -> dict:
        if not approved:
            raise ReleaseError("rollback needs explicit user approval")
        record = self.data["releases"].get(release_id)
        if not record:
            raise ReleaseError(f"unknown release: {release_id}")
        base = record.get("base_commit")
        if not base:
            raise ReleaseError("release has no base commit")
        reset = self.git("reset", "--hard", base)
        if reset.returncode != 0:
            raise ReleaseError(reset.stderr[-1000:] or "rollback failed")
        record["status"] = "rolled-back"
        record["updated_at"] = _iso()
        self._save()
        return {"ok": True, "release_id": release_id, "base_commit": base}

    def status(self) -> dict:
        return {"repo": self.repo(), "branch": self.branch() if self.repo() else "",
                "releases": list(self.data["releases"].values())}

    # Explicit release operations are never automatic.
    def push(self, *args, **kwargs):
        raise ReleaseError("automatic push is forbidden; a human must run git push")

    def merge(self, *args, **kwargs):
        raise ReleaseError("automatic merge is forbidden; a human must review and merge")

    def deploy(self, *args, **kwargs):
        raise ReleaseError("production deploy requires explicit human approval")

    def production_guard(self) -> dict:
        return {"push": "human-only", "merge": "human-only", "deploy": "human-only",
                "auto_push": False, "auto_merge": False, "auto_deploy": False}

    def publish_check(self, commit: str, *, approved: bool = False,
                      approved_commit: str = "") -> dict:
        """Validate a human publish approval; this method never pushes itself."""
        if not approved:
            raise ReleaseError("publish needs explicit human approval")
        if not commit or approved_commit != commit:
            raise ReleaseError("publish approval is not bound to this commit hash")
        if not self.repo():
            raise ReleaseError("workspace is not a git repository")
        exists = self.git("cat-file", "-e", f"{commit}^{{commit}}")
        if exists.returncode != 0:
            raise ReleaseError(f"commit not found: {commit}")
        import getpass
        record = {
            "ts": _iso(), "commit": commit, "approved_by": getpass.getuser(),
            "pushed": False, "action": "publish-approved",
        }
        try:
            audit = self.state / "release-approvals.jsonl"
            with audit.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        except OSError:
            pass
        return {"ok": True, "commit": commit, "pushed": False,
                "instruction": "human may now push the approved commit",
                "audit": record}
