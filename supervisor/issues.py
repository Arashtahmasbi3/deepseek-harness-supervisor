"""Issue detection, classification and deduplication for closed-loop repair."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path


def _iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _fingerprint(category: str, step_id: str, detail: str, file: str = "") -> str:
    text = "|".join((category, step_id, file, re.sub(r"\s+", " ", detail).strip().lower()))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:20]


@dataclass
class Issue:
    category: str
    title: str
    detail: str
    step_id: str
    task_id: str
    revision: int = 0
    severity: str = "medium"
    confidence: float = 0.8
    file: str = ""
    line: int = 0
    source: str = "checks"
    evidence: dict = field(default_factory=dict)
    fingerprint: str = ""
    status: str = "open"
    issue_id: str = ""
    created_at: str = ""

    def __post_init__(self):
        if not self.issue_id:
            self.issue_id = "iss-" + hashlib.sha256(
                (self.category + self.step_id + self.detail + self.file).encode("utf-8")
            ).hexdigest()[:12]
        if not self.fingerprint:
            self.fingerprint = _fingerprint(self.category, self.step_id, self.detail, self.file)
        if not self.created_at:
            self.created_at = _iso()
        if self.severity not in {"low", "medium", "high", "critical"}:
            self.severity = "medium"

    def to_dict(self) -> dict:
        return dict(self.__dict__)

    def dedupe_key(self) -> str:
        return self.fingerprint


class IssueStore:
    def __init__(self, project):
        self.project = project
        self.path = Path(project.state_dir) / "issues.json"
        self.lock_path = Path(project.state_dir) / "issues.lock"
        self.data = self._load()

    def _load(self) -> dict:
        try:
            value = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            value = {}
        if not isinstance(value, dict) or not isinstance(value.get("issues"), dict):
            value = {"version": 1, "issues": {}}
        value.setdefault("issues", {})
        return value

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)

    def add(self, issue: Issue) -> tuple[Issue, bool]:
        """Return (issue, created). Existing fingerprints are merged, not duplicated."""
        with open(self.lock_path, "a+", encoding="utf-8") as _lock:
            self.data = self._load()
            existing = self.data["issues"].get(issue.fingerprint)
            if existing:
                existing["last_seen_at"] = _iso()
                existing["occurrences"] = int(existing.get("occurrences") or 1) + 1
                existing["severity"] = max(
                    [existing.get("severity") or "medium", issue.severity],
                    key=lambda value: ["low", "medium", "high", "critical"].index(value)
                    if value in {"low", "medium", "high", "critical"} else 0,
                )
                self._save()
                return Issue(**{k: v for k, v in existing.items() if k in Issue.__dataclass_fields__}), False
            record = issue.to_dict()
            record["last_seen_at"] = issue.created_at
            record["occurrences"] = 1
            self.data["issues"][issue.fingerprint] = record
            self._save()
            return issue, True

    def all(self, status: str = "") -> list[dict]:
        self.data = self._load()
        items = list(self.data["issues"].values())
        if status:
            items = [item for item in items if item.get("status") == status]
        return items

    def resolve(self, issue_id: str) -> None:
        self.data = self._load()
        for item in self.data["issues"].values():
            if item.get("issue_id") == issue_id:
                item["status"] = "resolved"
                item["resolved_at"] = _iso()
        self._save()

    def open_for_step(self, step_id: str) -> list[dict]:
        return [item for item in self.all() if item.get("step_id") == step_id
                and item.get("status") == "open"]


def _run_analysis(workspace: Path, commands: list[str], timeout: float = 120) -> list[dict]:
    results = []
    for command in commands:
        if not str(command).strip():
            continue
        try:
            done = subprocess.run(
                command, cwd=str(workspace), shell=True, capture_output=True,
                text=True, encoding="utf-8", errors="replace", timeout=timeout,
            )
            output = (done.stdout or "") + "\n" + (done.stderr or "")
            results.append({
                "command": command,
                "ok": done.returncode == 0,
                "exit_code": done.returncode,
                "output": output[-4000:],
            })
        except subprocess.TimeoutExpired:
            results.append({"command": command, "ok": False, "exit_code": -1,
                            "output": f"timeout after {timeout}s"})
        except OSError as exc:
            results.append({"command": command, "ok": False, "exit_code": -1,
                            "output": str(exc)})
    return results


def _noise(path: str) -> bool:
    parts = Path(path).parts
    return any(part in {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache",
                        "node_modules", ".git"} for part in parts) or path.endswith(".pyc")


def detect(
    project,
    step,
    *,
    checks: list[dict] | None = None,
    result_error: str = "",
    files: list[str] | None = None,
    diff: str = "",
    revision: int = 0,
) -> list[Issue]:
    """Detect issues from checks, executor output, scope and optional analysis."""
    checks = list(checks or [])
    files = [path for path in (files or []) if not _noise(path)]
    cfg = project.section("correction") if hasattr(project, "section") else {}
    workspace = Path(project.workspace)
    issues: list[Issue] = []
    for check in checks:
        if check.get("ok"):
            continue
        detail = f"{check.get('name') or check.get('type')}: {check.get('detail') or 'check failed'}"
        category = "test"
        name = str(check.get("name") or "")
        if any(word in name.lower() for word in ("lint", "ruff", "flake", "mypy", "static")):
            category = "static"
        issues.append(Issue(
            category=category, title=f"failed check {check.get('name') or check.get('type')}",
            detail=detail, step_id=str(step.id), task_id=str(step.id),
            revision=revision, severity="high", confidence=0.99,
            source="checks", evidence={"check": check, "diff": diff[:4000]},
        ))
    if result_error:
        issues.append(Issue(
            category="run", title="executor failure", detail=str(result_error)[:2000],
            step_id=str(step.id), task_id=str(step.id), revision=revision,
            severity="high", confidence=0.95, source="executor",
            evidence={"diff": diff[:4000]},
        ))
    scope = list(getattr(step, "file_scope", []) or [])
    if scope:
        outside = [path for path in files if path not in scope and not any(
            path.startswith(prefix.rstrip("/") + "/") for prefix in scope
        )]
        if outside:
            issues.append(Issue(
                category="scope", title="changes outside declared file scope",
                detail="outside scope: " + ", ".join(outside[:20]),
                step_id=str(step.id), task_id=str(step.id), revision=revision,
                severity="medium", confidence=0.85, source="diff",
                file=outside[0], evidence={"files": outside[:50], "allowed": scope},
            ))
    for category, key in (("static", "static_commands"), ("security", "security_commands")):
        commands = [str(c) for c in (cfg.get(key) or []) if str(c).strip()]
        for item in _run_analysis(workspace, commands):
            if item["ok"]:
                continue
            issue = Issue(
                category=category, title=f"{category} analysis failed: {item['command']}",
                detail=item["output"] or f"exit {item['exit_code']}",
                step_id=str(step.id), task_id=str(step.id), revision=revision,
                severity="high" if category == "security" else "medium",
                confidence=0.9, source=category,
                evidence={"command": item["command"], "exit_code": item["exit_code"],
                          "output": item["output"]},
            )
            issues.append(issue)
    return issues


def record(project, issues: list[Issue]) -> list[dict]:
    store = IssueStore(project)
    recorded = []
    for issue in issues:
        item, _created = store.add(issue)
        recorded.append(item.to_dict() if hasattr(item, "to_dict") else item)
    return recorded
