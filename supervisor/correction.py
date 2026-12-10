"""Closed-loop correction: detect → Revision Request → Producer → verify → review.

This is the Supervisor-side controller. It deliberately uses the transport
neutral `AgentCommunicationLayer`, so the same loop works with DSH today and a
future Codex/OpenHands adapter.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import time
from datetime import datetime
from pathlib import Path

from . import acceptance, evidence, executor, issues as issues_mod
from .agent_comm import AgentCommunicationLayer
from .revision import Revision, RevisionStore, format_request
from .state import STEPS_BLOCKED, STEPS_PASSED, STEPS_PENDING, Store


def _iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _ignored_path(path: str) -> bool:
    parts = Path(path).parts
    return any(part in {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache",
                        "node_modules", ".git"} for part in parts) or path.endswith(".pyc")


class Verifier:
    """Runs failed checks, regression commands, diff/scope analysis."""

    def __init__(self, project, step):
        self.project = project
        self.step = step
        self.workspace = Path(project.workspace)

    def run(self, attempt: int = 1, extra_commands: list[str] | None = None) -> dict:
        # A repair often rewrites a file with the same byte length in the same
        # second. CPython's timestamp/size-based .pyc check can then reuse the
        # old bytecode; clear caches so verification tests the new source.
        for cache in self.workspace.rglob("__pycache__"):
            shutil.rmtree(cache, ignore_errors=True)
        values = executor.placeholders(self.project, self.step, attempt)
        checks = acceptance.run_checks(self.project, self.workspace, self.step, values)
        files = [path for path in evidence.changed_files(self.workspace)
                 if not _ignored_path(path)]
        diff = evidence.diff_stat(self.workspace)
        scope = list(getattr(self.step, "file_scope", []) or [])
        outside = []
        if scope:
            outside = [path for path in files if path not in scope and not any(
                path.startswith(prefix.rstrip("/") + "/") for prefix in scope
            )]
        regression = []
        commands = list(extra_commands or [])
        cfg = self.project.section("correction") if hasattr(self.project, "section") else {}
        commands += [str(c) for c in (cfg.get("regression_commands") or []) if str(c).strip()]
        for command in commands:
            try:
                done = subprocess.run(
                    command, cwd=str(self.workspace), shell=True, capture_output=True,
                    text=True, encoding="utf-8", errors="replace", timeout=180,
                )
                regression.append({
                    "command": command, "ok": done.returncode == 0,
                    "exit_code": done.returncode,
                    "output": ((done.stdout or "") + "\n" + (done.stderr or ""))[-3000:],
                })
            except (OSError, subprocess.TimeoutExpired) as exc:
                regression.append({"command": command, "ok": False, "exit_code": -1,
                                   "output": str(exc)[:1000]})
        return {
            "checks": checks,
            "files": files,
            "diff": diff,
            "scope_ok": not outside,
            "outside_scope": outside,
            "regression": regression,
            "workspace_dirty": bool(files),
            "tests": self._tests(files),
        }

    def _tests(self, files: list[str]) -> dict | None:
        cfg = self.project.section("tests") if hasattr(self.project, "section") else {}
        if not cfg.get("enabled", False):
            return None
        try:
            from .test_orchestrator import TestOrchestrator
            return TestOrchestrator(self.project, self.step, role="reviewer").run(
                files=files, regression=True
            )
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "summary": {"ok": False},
                    "results": [{"suite": "orchestrator", "status": "error",
                                 "error": f"{type(exc).__name__}: {exc}"}]}


class IndependentReviewer:
    """A separate review gate over machine evidence, not the Producer's claim."""

    def review(self, project, step, revision: Revision, evidence_data: dict,
               issues: list[dict]) -> dict:
        failed = [check for check in evidence_data.get("checks") or [] if not check.get("ok")]
        regression_failed = [item for item in evidence_data.get("regression") or [] if not item.get("ok")]
        if failed:
            return {
                "verdict": "fail", "confidence": 0.98,
                "reason": "failed checks: " + ", ".join(str(c.get("name")) for c in failed[:5]),
                "gaps": [f"{c.get('name')}: {c.get('detail')}" for c in failed[:5]],
            }
        if regression_failed:
            return {
                "verdict": "fail", "confidence": 0.9,
                "reason": "regression command failed",
                "gaps": [str(item.get("command")) for item in regression_failed[:5]],
            }
        if not evidence_data.get("scope_ok", True):
            return {
                "verdict": "fail", "confidence": 0.95,
                "reason": "changes outside allowed scope",
                "gaps": ["outside scope: " + ", ".join(evidence_data.get("outside_scope") or [])],
            }
        tests = evidence_data.get("tests")
        if tests is not None and not tests.get("ok", False):
            return {
                "verdict": "fail", "confidence": 0.95,
                "reason": "test orchestrator reported failures",
                "gaps": [f"{r.get('suite')}: {r.get('status')} {r.get('reason') or ''}"
                         for r in (tests.get("results") or []) if r.get("status") in {"fail", "error"}][:5],
            }
        if issues:
            return {
                "verdict": "fail", "confidence": 0.8,
                "reason": "open issues remain",
                "gaps": [str(item.get("title")) for item in issues[:5]],
            }
        return {"verdict": "pass", "confidence": 0.9,
                "reason": "all checks passed and diff is within scope", "gaps": []}


class ClosedLoopCorrector:
    """Run revisions until the checks pass, progress stops, or attempts end."""

    def __init__(
        self,
        project,
        step,
        *,
        layer: AgentCommunicationLayer | None = None,
        verifier: Verifier | None = None,
        reviewer=None,
        max_attempts: int = 3,
        timeout: float = 300.0,
        producer: str = "",
        session_id: str = "",
        force: bool = False,
        store=None,
        commit_fn=None,
        judge_fn=None,
    ):
        self.project = project
        self.step = step
        self.store = store
        self.commit_fn = commit_fn
        self.judge_fn = judge_fn
        self.layer = layer or AgentCommunicationLayer(root=getattr(project, "root", None))
        self.verifier = verifier or Verifier(project, step)
        if reviewer is None and (
            project.section("reviewers").get("enabled", False)
            if hasattr(project, "section") else False
        ):
            from .multiagent import ReviewBoard
            reviewer = ReviewBoard.from_config(project)
        self.reviewer = reviewer or IndependentReviewer()
        self.max_attempts = max(1, int(max_attempts))
        self.timeout = float(timeout)
        self.producer = producer
        self.session_id = session_id
        self.force = bool(force)
        self.revisions = RevisionStore(project)
        self.issue_store = issues_mod.IssueStore(project)
        self.seen_diffs: set[str] = set()
        self.no_progress = 0
        self.history: list[dict] = []

    def _hash(self, value: str) -> str:
        return hashlib.sha256(value.encode("utf-8")).hexdigest()[:16]

    def _detect(self, evidence_data: dict, revision: int) -> list[dict]:
        found = issues_mod.detect(
            self.project, self.step,
            checks=evidence_data.get("checks") or [],
            files=evidence_data.get("files") or [],
            diff=evidence_data.get("diff") or "",
            revision=revision,
        )
        return issues_mod.record(self.project, found)

    def _producer(self, prompt: str, revision: Revision) -> dict:
        adapter, reason = self.layer.registry.select(
            task_type="self_correcting",
            requires=["streaming", "events"],
            preferred=self.producer or str(
                (self.project.section("executor") if hasattr(self.project, "section") else {})
                .get("producer") or ""
            ),
        )
        self.producer = adapter.name
        revision.producer = adapter.name
        self.revisions.update(revision.revision_id, producer=adapter.name,
                              status="in_progress", updated_at=_iso())
        if self.session_id:
            try:
                result = self.layer.send_message(
                    self.session_id, prompt, timeout=self.timeout, task_id=revision.task_id
                )
            except Exception as exc:  # noqa: BLE001
                result = {"ok": False, "error": f"{type(exc).__name__}: {exc}",
                          "session_id": self.session_id}
        else:
            result = self.layer.dispatch(
                mission_id=(self._mission_id()),
                task_id=revision.task_id,
                prompt=prompt,
                workspace=self.project.workspace,
                producer=adapter.name,
                requires=["streaming", "events"],
                timeout=self.timeout,
                config=dict(self.project.section("executor")),
                task_type="self_correcting",
            )
        result["selection"] = reason
        return result

    def _mission_id(self) -> str:
        try:
            from . import intake
            mission = intake.load(self.project)
            return (mission or {}).get("id") or f"mission-{self.project.name}"
        except Exception:  # noqa: BLE001
            return f"mission-{self.project.name}"

    def _update_state(self, *, accepted: bool, escalated: bool, reason: str) -> None:
        try:
            store = self.store
            if store is None:
                from .plan import load_plan
                _meta, all_steps = load_plan(self.project)
                store = Store(self.project.state_dir, self.project.name,
                              self.project.goal_text(), all_steps or [self.step])
            if accepted:
                store.transition(self.step.id, STEPS_PASSED,
                                 blocked_reason="", gaps=[], finished_at=_iso())
                counts = store.counts()
                all_passed = (
                    counts.get("pending", 0) == 0
                    and counts.get("running", 0) == 0
                    and counts.get("failed", 0) == 0
                    and counts.get("blocked", 0) == 0
                )
                store.set_phase("done" if all_passed else "running",
                                "closed-loop correction accepted")
            elif escalated:
                store.transition(self.step.id, STEPS_BLOCKED,
                                 blocked_reason=reason, gaps=[reason])
                store.set_phase("blocked", reason)
            store.log("correction", reason)
            store.save()
        except Exception:  # noqa: BLE001
            pass

    def _escalate(self, reason: str, revision: dict | None) -> dict:
        path = Path(self.project.state_dir) / "ESCALATION.md"
        lines = [
            "# Escalation — closed-loop correction",
            "",
            f"- Project: {self.project.name}",
            f"- Step: {self.step.id}",
            f"- Attempts: {len(self.history)}",
            f"- Reason: {reason}",
            "",
            "## Revisions",
        ]
        for item in self.history:
            lines.append(f"- {item.get('revision_id')}: {item.get('status')} — {item.get('reason')}")
        lines += ["", "## Evidence", "```json",
                  json.dumps(self.history[-3:], ensure_ascii=False, indent=2)[:12000],
                  "```", ""]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(lines), encoding="utf-8")
        self._update_state(accepted=False, escalated=True, reason=reason)
        return {"accepted": False, "escalated": True, "reason": reason,
                "escalation_file": str(path), "revisions": self.history}

    def _test_issues(self, evidence_data: dict) -> list[dict]:
        tests = evidence_data.get("tests") or {}
        out = []
        for result in tests.get("results") or []:
            if result.get("status") not in {"fail", "error"}:
                continue
            suite = str(result.get("suite") or "test")
            detail = " ".join(str(result.get(key) or "") for key in (
                "reason", "error", "screenshot", "expected_hash", "actual_hash"
            )).strip()
            out.append({
                "category": "visual" if suite in {"visual", "ui", "browser"} else "test",
                "title": f"{suite} failure",
                "detail": detail[:1200] or f"{suite} suite failed",
                "severity": "high",
                "confidence": 0.95,
                "source": "test-orchestrator",
                "evidence": result,
            })
        return out

    def run(self) -> dict:
        cfg = self.project.section("correction") if hasattr(self.project, "section") else {}
        if not cfg.get("enabled", True) and not self.force:
            return {"accepted": False, "escalated": False, "skipped": True,
                    "reason": "correction disabled", "revisions": []}
        before = self.verifier.run()
        initial_issues = self._detect(before, 0)
        initial_issues.extend(self._test_issues(before))
        if not initial_issues and all(c.get("ok") for c in before.get("checks") or []):
            return {"accepted": True, "escalated": False, "reason": "already passing",
                    "revisions": [], "evidence": before}
        previous = None
        for attempt in range(1, self.max_attempts + 1):
            revision = Revision(
                project=self.project.name,
                step_id=self.step.id,
                task_id=f"{self.step.id}-rev{attempt}",
                issue_ids=[item.get("issue_id") or item.get("fingerprint") for item in initial_issues],
                attempt=attempt,
                parent_revision=(previous or {}).get("revision_id", "") if previous else "",
                acceptance_violated=list(getattr(self.step, "acceptance", []) or []),
                expected_change=(
                    "Fix the failing checks with a different approach."
                    if attempt > 1 else "Fix the failing checks at the root cause."
                ),
                allowed_scope=list(getattr(self.step, "file_scope", []) or []),
                required_tests=list(getattr(self.step, "required_tests", []) or []),
                session_id=self.session_id,
                before=before,
                status="requested",
                evidence={"issues": initial_issues},
            )
            self.revisions.add(revision)
            prompt = format_request(self.project, self.step, revision, initial_issues,
                                    previous=previous)
            result = self._producer(prompt, revision)
            self.session_id = str(result.get("session_id") or self.session_id or "")
            self.revisions.update(
                revision.revision_id, status="delivered" if result.get("ok") else "failed",
                session_id=self.session_id, producer=self.producer,
                result={k: result.get(k) for k in ("ok", "final", "error", "status",
                                                    "session_id", "task_id", "usage")},
            )
            after = self.verifier.run(attempt=attempt)
            open_issues = self._detect(after, attempt)
            review = self.reviewer.review(self.project, self.step, revision, after, open_issues)
            diff_hash = self._hash(str(after.get("diff") or "") + json.dumps(
                [ (c.get("name"), c.get("ok")) for c in after.get("checks") or [] ],
                ensure_ascii=False))
            before_fingerprints = {item.get("fingerprint") for item in initial_issues}
            after_fingerprints = {item.get("fingerprint") for item in open_issues}
            repeated_diff = diff_hash in self.seen_diffs
            self.seen_diffs.add(diff_hash)
            no_progress = (
                not result.get("ok")
                or repeated_diff
                or (after_fingerprints == before_fingerprints
                    and not after.get("workspace_dirty"))
                or len(open_issues) > len(initial_issues)
            )
            if no_progress:
                self.no_progress += 1
            else:
                self.no_progress = 0
            record = {
                "revision_id": revision.revision_id,
                "attempt": attempt,
                "status": revision.status,
                "producer": self.producer,
                "session_id": self.session_id,
                "result": result,
                "review": review,
                "before": before,
                "after": after,
                "issues_before": initial_issues,
                "issues_after": open_issues,
                "no_progress": no_progress,
                "diff_hash": diff_hash,
            }
            self.history.append(record)
            self.revisions.update(
                revision.revision_id,
                status="accepted" if review.get("verdict") == "pass" else "rejected",
                after=after, review=review, evidence={"issues": open_issues},
                no_progress=no_progress, diff_hash=diff_hash,
            )
            if review.get("verdict") == "pass":
                if self.judge_fn is not None:
                    judged = self.judge_fn(self.step, after)
                    if not judged.get("ok"):
                        return self._escalate(
                            "correction passed reviewer but judge failed: " +
                            str(judged.get("reason") or "judge rejected"),
                            self.revisions.get(revision.revision_id),
                        )
                if self.commit_fn is not None:
                    commit = self.commit_fn(self.step, after)
                    if not commit.get("ok"):
                        return self._escalate(
                            "correction passed review but commit failed: " +
                            str(commit.get("error") or "commit failed"),
                            self.revisions.get(revision.revision_id),
                        )
                for issue in open_issues:
                    self.issue_store.resolve(str(issue.get("issue_id")))
                self._update_state(accepted=True, escalated=False,
                                   reason=f"accepted {revision.revision_id}")
                return {"accepted": True, "escalated": False,
                        "reason": review.get("reason"), "revision": revision.to_dict(),
                        "review": review, "evidence": after, "revisions": self.history,
                        "session_id": self.session_id}
            if review.get("requires_human"):
                return self._escalate(
                    "specialized reviewer disagreement/security veto: " +
                    str(review.get("reason") or ""),
                    self.revisions.get(revision.revision_id),
                )
            previous = self.revisions.get(revision.revision_id) or revision.to_dict()
            if self.no_progress >= 2:
                return self._escalate("no progress across revisions", previous)
            # A second consecutive failure switches the producer if possible.
            if attempt >= 2 and len(self.layer.registry.adapters) > 1:
                alternatives = [name for name in self.layer.registry.adapters
                                if name != self.producer]
                if alternatives:
                    self.producer = alternatives[0]
                    self.history[-1]["strategy_change"] = f"switch producer to {self.producer}"
            initial_issues = open_issues or initial_issues
            before = after
        return self._escalate(f"max revision attempts ({self.max_attempts}) reached",
                              self.history[-1] if self.history else None)
