"""Independent Revision Request model and persistent history."""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path


def _iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


@dataclass
class Revision:
    project: str
    step_id: str
    task_id: str
    issue_ids: list[str] = field(default_factory=list)
    attempt: int = 1
    parent_revision: str = ""
    acceptance_violated: list[str] = field(default_factory=list)
    expected_change: str = ""
    allowed_scope: list[str] = field(default_factory=list)
    required_tests: list[str] = field(default_factory=list)
    status: str = "requested"
    session_id: str = ""
    producer: str = ""
    before: dict = field(default_factory=dict)
    after: dict = field(default_factory=dict)
    result: dict = field(default_factory=dict)
    evidence: dict = field(default_factory=dict)
    created_at: str = ""
    updated_at: str = ""
    revision_id: str = ""

    def __post_init__(self):
        if not self.created_at:
            self.created_at = _iso()
        if not self.updated_at:
            self.updated_at = self.created_at
        if not self.revision_id:
            digest = hashlib.sha256(
                (self.project + self.step_id + str(self.attempt) + self.created_at).encode("utf-8")
            ).hexdigest()[:12]
            self.revision_id = "rev-" + digest

    def to_dict(self) -> dict:
        return dict(self.__dict__)

    @classmethod
    def from_dict(cls, raw: dict) -> "Revision":
        fields = {k: v for k, v in raw.items() if k in cls.__dataclass_fields__}
        return cls(**fields)


class RevisionStore:
    def __init__(self, project):
        self.project = project
        self.path = Path(project.state_dir) / "revisions.json"
        self.data = self._load()

    def _load(self) -> dict:
        try:
            value = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            value = {}
        if not isinstance(value, dict) or not isinstance(value.get("revisions"), dict):
            value = {"version": 1, "revisions": {}}
        value.setdefault("revisions", {})
        return value

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)

    def add(self, revision: Revision) -> dict:
        self.data = self._load()
        self.data["revisions"][revision.revision_id] = revision.to_dict()
        self._save()
        return revision.to_dict()

    def get(self, revision_id: str) -> dict | None:
        self.data = self._load()
        return self.data["revisions"].get(revision_id)

    def update(self, revision_id: str, **fields) -> dict:
        self.data = self._load()
        record = self.data["revisions"].get(revision_id)
        if not record:
            raise KeyError(f"unknown revision: {revision_id}")
        record.update(fields)
        record["updated_at"] = _iso()
        self._save()
        return dict(record)

    def for_step(self, step_id: str) -> list[dict]:
        self.data = self._load()
        items = [item for item in self.data["revisions"].values() if item.get("step_id") == step_id]
        return sorted(items, key=lambda item: (int(item.get("attempt") or 0), item.get("created_at") or ""))

    def all(self) -> list[dict]:
        return list(self.data.get("revisions", {}).values())


def format_request(project, step, revision: Revision, issues: list[dict],
                   previous: dict | None = None) -> str:
    """Prompt text handed to the Producer; it never contains hidden scope expansions."""
    lines = [
        f"# Revision Request {revision.revision_id} (attempt {revision.attempt})",
        f"Project: {project.name} | step: {step.id} | task: {revision.task_id}",
        "",
        "The machine checks failed. Fix the root cause; do not merely describe it.",
        "",
        "## Issues",
    ]
    for issue in issues:
        lines.append(f"- [{issue.get('severity') or 'medium'}] {issue.get('title')}: "
                     f"{str(issue.get('detail') or '')[:1200]}")
    lines += ["", "## Acceptance criteria violated"]
    lines += [f"- {item}" for item in revision.acceptance_violated] or ["- (see step)"]
    lines += ["", "## Expected change", revision.expected_change or "- make the failing checks pass"]
    lines += ["", "## Allowed files"]
    lines += [f"- {item}" for item in revision.allowed_scope] or ["- current step scope"]
    lines += ["", "## Required tests after the fix"]
    lines += [f"- {item}" for item in revision.required_tests] or ["- rerun all step checks"]
    if previous:
        lines += [
            "", "## Previous failed revision (do NOT repeat it)",
            f"- {previous.get('revision_id')}: {previous.get('expected_change') or ''}",
            f"- {str(previous.get('result') or {})[:600]}",
        ]
    lines += [
        "",
        "## Rules",
        "- Change only the allowed files.",
        "- Preserve existing behavior; run the required tests.",
        "- If the right fix requires scope outside the allowed files, explain why instead of editing them.",
        "- End with a short summary and the exact commands/tests you ran.",
    ]
    return "\n".join(lines)
