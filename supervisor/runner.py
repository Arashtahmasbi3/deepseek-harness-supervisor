"""The supervised loop. Code owns the control plane; models only decide pass/fail."""

from __future__ import annotations

import os
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path

from . import acceptance, docs, evidence, executor, gate, preflight
from .locks import ProjectBusy, ProjectLockManager
from .ollama import Judge
from .plan import load_plan, validate
from .settings import Project
from .state import (
    STEPS_BLOCKED,
    STEPS_FAILED,
    STEPS_PASSED,
    STEPS_PENDING,
    STEPS_RUNNING,
    STEPS_UNREVIEWED,
    Store,
    now,
)

PHASE_FA_NAME = {
    "idle": "آماده",
    "running": "در حال اجرا",
    "paused": "توقف موقت",
    "done": "تمام شد",
    "blocked": "نیاز به تصمیم انسان",
    "error": "خطا",
}


class Supervisor:
    def __init__(self, project: Project, lock: bool = False, mode: str = "run"):
        self.project = project
        self.mode = mode
        self.run_id = uuid.uuid4().hex
        self.lock_manager = ProjectLockManager(root=getattr(project, "root", None))
        self.lock = None
        self.lock_error = ""
        if lock:
            # Acquire before Store: constructing a Store writes state.json and
            # must not race a process that already owns the project.
            self.lock = self.lock_manager.acquire(project, mode=mode, run_id=self.run_id)
        try:
            project.ensure_dirs()
            self.plan_meta, self.steps = load_plan(project)
            errors = validate(project, self.steps)
            if errors:
                raise SystemExit("plan invalid:\n  - " + "\n  - ".join(errors))
            self.store = Store(project.state_dir, project.name, project.goal_text(), self.steps)
            if self.lock is not None:
                self._mark_busy()
        except BaseException:
            if self.lock is not None:
                self.lock.release()
                self.lock = None
            raise
        self.judge = Judge(project.section("judge"))
        self.exec_cfg = project.section("executor")
        self.limits = project.section("limits")
        self.git_cfg = project.section("git")
        self.pause_flag = threading.Event()
        self.abort_flag = threading.Event()
        self.t0: float | None = None
        self.fatal = ""

    def _mark_busy(self) -> None:
        self.store.set_busy(
            {
                "project": self.project.name,
                "run_id": self.run_id,
                "pid": os.getpid(),
                "mode": self.mode,
                "started_at": now(),
                "lease_s": self.lock_manager.lease_s if self.lock else None,
                "owner": self.lock.meta if self.lock else None,
            }
        )

    def _release_lock(self) -> None:
        if self.lock is None:
            return
        try:
            self.store.clear_busy(self.run_id)
        except Exception:  # noqa: BLE001 - release must continue
            pass
        self.lock.release()
        self.lock = None

    # ---------- meta ----------
    def meta(self) -> dict:
        elapsed = 0 if not self.t0 else int(time.monotonic() - self.t0)
        return {
            "mode": {
                "executor": self.exec_cfg.get("mode"),
                "judge": self.judge.model,
                "judge_enabled": self.judge.enabled,
                "permission_mode": self.exec_cfg.get("permission_mode"),
            },
            "limits": self.limits,
            "elapsed_s": elapsed,
            "paused": self.pause_flag.is_set(),
            "aborted": self.abort_flag.is_set(),
            "workspace": str(self.project.workspace),
        }

    def snapshot(self) -> dict:
        return self.store.snapshot(self.meta())

    # ---------- loop ----------
    def run(self) -> bool:
        self.t0 = time.monotonic()
        if self.lock is None:
            try:
                self.lock = self.lock_manager.acquire(self.project, mode=self.mode, run_id=self.run_id)
                self._mark_busy()
            except ProjectBusy as exc:
                self.lock_error = str(exc)
                print(f"[supervisor] busy: {exc}")
                return False
        self.store.data["started_at"] = self.store.data.get("started_at") or now()
        self.store.set_phase("running", "")
        self.store.log("lock", f"run {self.run_id} acquired project lock")
        try:
            self._run_locked()
        finally:
            try:
                self._write_report()
            finally:
                try:
                    self.store.save()
                finally:
                    self._release_lock()
        return True

    def _run_locked(self) -> None:
        from . import intake

        block = intake.gate(self.project)
        if block:
            self.store.set_phase("blocked", block)
            self.store.log("approval", block)
            return
        judge_cfg = self.project.section("judge")
        current = next((s for s in self.steps if self.store.step(s.id)["status"] != STEPS_PASSED), None)
        if self.judge.enabled and current is not None:
            ready, detail = preflight.check(judge_cfg, use_judge=True)
            if not ready:
                action = preflight.write_action(self.project, current.id, current.title, detail)
                self.store.set_phase("blocked", f"داور در دسترس نیست: {str(detail)[:200]}")
                self.store.log("preflight", f"{current.id}: {str(detail)[:200]}")
                self.store.data["preflight_action"] = str(action)
                self.store.save()
                return
            # Do NOT reopen unreviewed steps: they keep the producer evidence
            # from the previous attempt and are re-reviewed, not re-executed.
            unreviewed = [
                s.id for s in self.steps
                if self.store.step(s.id).get("status") == STEPS_UNREVIEWED
            ]
            if unreviewed:
                self.store.log("preflight", "judge is back; re-reviewing: " + ", ".join(unreviewed))
        if self.git_cfg.get("enabled", True):
            repo_ok, repo_msg = evidence.ensure_repo(self.project.workspace, self.git_cfg)
            self.store.log("git", repo_msg)
            if not repo_ok:
                self.store.set_phase("error", "مخزن git آماده نشد: " + repo_msg)
                return
        created = docs.ensure_docs(self.project)
        if created:
            self.store.log("docs", "ساخته شد: " + ", ".join(created))
        docs.write_checklist(self.project, self.steps, self.store)
        self.store.log("run", f"started with {len(self.steps)} step(s)")
        self._recover_interrupted()
        try:
            self._loop()
        except Exception as exc:  # noqa: BLE001 - surface, never lose the ledger
            self.store.log("error", f"supervisor crashed: {exc}")
            self.store.set_phase("error", f"خطای اجرایی: {exc}")
            raise

    def _recover_interrupted(self) -> None:
        """Turn a stale `running` marker into retryable evidence, never a pass."""
        for step in self.steps:
            state = self.store.step(step.id)
            if state.get("status") != STEPS_RUNNING:
                continue
            record = state.get("last_attempt")
            if isinstance(record, dict) and record.get("attempt_id") and record.get("checks"):
                self.store.transition(
                    step.id, STEPS_UNREVIEWED,
                    reason="recovered after interrupted run; stored evidence pending review",
                    review_pending=True,
                )
                self.store.log("recovery", f"{step.id}: interrupted running step has stored evidence")
            else:
                self.store.transition(
                    step.id, STEPS_FAILED,
                    reason="interrupted before a complete attempt record",
                    blocked_reason="",
                )
                self.store.log("recovery", f"{step.id}: interrupted before result; retry allowed")

    def _loop(self) -> None:
        while True:
            if not self._run_steps():
                return
            if not self._extend_with_followups():
                break
        if self.store.data.get("phase") == "blocked":
            return
        self._finish("done", "همه مراحل تأیید شدند")

    def _limits(self) -> int:
        try:
            return max(1, int(self.limits.get("max_attempts_per_step", 2)))
        except (TypeError, ValueError):
            return 2

    def _producer_attempts(self, state: dict) -> int:
        if "producer_attempts" in state:
            return int(state.get("producer_attempts") or 0)
        return int(state.get("attempts") or 0)

    def _has_review_evidence(self, state: dict) -> bool:
        record = state.get("last_attempt")
        return isinstance(record, dict) and bool(record.get("attempt_id")) and bool(record.get("producer_ok"))

    def _judge_correction(self, step, evidence_data: dict | None = None) -> dict:
        if not self.judge.enabled:
            return {"ok": True, "verdict": None, "reason": "judge disabled"}
        data = evidence_data or {}
        checks = data.get("checks") or []
        files = data.get("files") or []
        result = executor.ExecResult(True, 0, output="", mode="correction")
        try:
            digest = evidence.build_digest(
                self.project.goal_text(), step, result, checks, files,
                str(data.get("diff") or ""),
                previews=evidence.file_previews(self.project.workspace, files),
                structure=evidence.file_structure(self.project.workspace, files),
                inventory=evidence.workspace_inventory(self.project.workspace),
                rules=docs.master_prompt(self.project),
            )
            verdict = self.judge.verdict(digest)
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": f"judge error: {exc}"}
        passed, note = gate.decide(
            self.project.section("judge"),
            bool(checks) and all(item.get("ok") for item in checks),
            verdict, None,
        )
        human, reason = gate.needs_human(self.project, verdict)
        if human:
            return {"ok": False, "verdict": verdict, "reason": reason,
                    "gaps": verdict.get("gaps") or [reason]}
        return {"ok": bool(passed), "verdict": verdict, "reason": note}

    def _commit_correction(self, step, evidence_data: dict | None = None) -> dict:
        if not self.git_cfg.get("enabled", True):
            return {"ok": True, "commit": ""}
        commit = evidence.commit_step(self.project.workspace, f"step {step.id}: {step.title}")
        if commit is None:
            return {"ok": False, "error": "commit failed"}
        state = self.store.step(step.id)
        state["commit"] = commit
        self.store.save()
        return {"ok": True, "commit": commit}

    def _run_steps(self) -> bool:
        max_attempts = self._limits()
        for step in self.steps:
            state = self.store.step(step.id)
            if state["status"] == STEPS_PASSED:
                continue
            if state["status"] == STEPS_UNREVIEWED:
                if self._has_review_evidence(state):
                    self.store.log("review", f"{step.id}: re-reviewing stored attempt")
                    self._review_existing(step)
                    state = self.store.step(step.id)
                    if state["status"] == STEPS_PASSED:
                        continue
                    if state["status"] == STEPS_UNREVIEWED:
                        self._finish("blocked", "داور در دسترس نیست — شواهد برای بازبینی مجدد نگه داشته شد")
                        return False
                else:
                    self.store.transition(
                        step.id, STEPS_PENDING,
                        reason="unreviewed without stored evidence",
                        review_pending=False,
                        finished_at=None,
                    )
                    state = self.store.step(step.id)
            if self._over_budget():
                return False
            while self._producer_attempts(state) < max_attempts:
                if not self._wait_if_paused():
                    return False
                self._attempt(step)
                state = self.store.step(step.id)
                if state["status"] == STEPS_BLOCKED:
                    self._finish("blocked", state.get("blocked_reason") or "needs human")
                    return False
                if state["status"] == STEPS_UNREVIEWED:
                    self._finish("blocked", "داور در دسترس نیست — شواهد برای بازبینی مجدد نگه داشته شد")
                    return False
                if self.fatal:
                    self._finish("error", self.fatal)
                    return False
                if state["status"] == STEPS_PASSED:
                    break
            if self.store.step(step.id)["status"] != STEPS_PASSED:
                core_cfg = self.project.section("correction")
                if core_cfg.get("enabled", False):
                    from .correction import ClosedLoopCorrector

                    session_file = self.project.state_dir / "agent-session.txt"
                    session_id = session_file.read_text(encoding="utf-8").strip() if session_file.is_file() else ""
                    corrector = ClosedLoopCorrector(
                        self.project, step,
                        max_attempts=int(core_cfg.get("max_attempts") or 3),
                        timeout=float(core_cfg.get("timeout_s") or 300),
                        producer=str(core_cfg.get("producer") or ""),
                        session_id=session_id,
                        store=self.store,
                        commit_fn=self._commit_correction,
                        judge_fn=self._judge_correction,
                    )
                    correction = corrector.run()
                    if correction.get("accepted"):
                        continue
                    reason = f"closed-loop correction escalated: {correction.get('reason')}"
                    self.store.transition(step.id, STEPS_BLOCKED, blocked_reason=reason)
                    self.store.data["stats"]["blocked_events"] += 1
                    self.store.save()
                    self._finish("blocked", reason)
                    return False
                reason = f"max producer attempts ({max_attempts}) reached without a passing review"
                self.store.transition(step.id, STEPS_BLOCKED, blocked_reason=reason)
                self.store.data["stats"]["blocked_events"] += 1
                self.store.save()
                self.store.log("blocked", f"{step.id}: {reason}")
                self._finish("blocked", f"مرحله {step.id} پس از تلاش‌های مجاز تأیید نشد")
                return False
        return True

    def _wait_if_paused(self) -> bool:
        while self.pause_flag.is_set() and not self.abort_flag.is_set():
            time.sleep(0.4)
        return not self.abort_flag.is_set()

    def _over_budget(self) -> bool:
        elapsed_min = (time.monotonic() - (self.t0 or time.monotonic())) / 60
        stats = self.store.data["stats"]
        for key in ("executor_calls", "judge_calls", "blocked_events"):
            stats.setdefault(key, 0)
        checks = [
            (elapsed_min > float(self.limits.get("max_total_minutes", 120)), "زمان مجاز تمام شد"),
            (stats["executor_calls"] >= int(self.limits.get("max_executor_calls", 60)), "سقف اجراها تمام شد"),
            (stats["judge_calls"] >= int(self.limits.get("max_judge_calls", 60)), "سقف داوریها تمام شد"),
        ]
        max_tokens = int(self.limits.get("max_total_tokens", 0) or 0)
        if max_tokens > 0:
            checks.append(
                (int(stats.get("total_tokens") or 0) >= max_tokens, "سقف توکن تمام شد")
            )
        for hit, message in checks:
            if hit:
                self._finish("error", message)
                return True
        return False

    # ---------- one attempt ----------
    def _attempt(self, step) -> None:
        state = self.store.step(step.id)
        previous_gaps = list(state.get("gaps") or [])
        producer = self._producer_attempts(state) + 1
        attempt_id = f"a-{uuid.uuid4().hex[:10]}"
        self.store.transition(
            step.id,
            STEPS_RUNNING,
            attempts=max(producer, int(state.get("review_attempts") or 0)),
            producer_attempts=producer,
            started_at=now(),
            finished_at=None,
            gaps=[],
            checks=[],
            review_pending=False,
            blocked_reason="",
        )
        self.store.data["current"] = step.id
        self.store.save()
        self.store.log("attempt", f"{step.id} producer attempt {producer} ({attempt_id})", step=step.id)

        workspace = self.project.workspace
        mode = (self.exec_cfg.get("mode") or "script").lower()
        session = ""
        if mode == "dsh" and self.exec_cfg.get("session_mode") == "per_project":
            session = self.store.data.get("dsh_session") or ""
        result = executor.run(
            self.project,
            step,
            workspace,
            producer,
            session_id=session,
            gaps=previous_gaps,
        )
        session_continued = bool(session)
        executions = 1
        if result.meta.get("stale_session") and session:
            policy = str(self.exec_cfg.get("session_recovery") or "new_session").lower()
            old_session = session
            self.store.log(
                "session",
                f"{step.id}: stale DSH session {old_session[:60]} (policy={policy})",
                step=step.id,
            )
            if policy == "fail":
                result.error = (result.error or "STALE_SESSION") + " (recovery policy=fail)"
            else:
                self.store.data["dsh_session"] = ""
                files_before = []
                diff_before = ""
                try:
                    files_before = evidence.changed_files(workspace)
                    diff_before = evidence.diff_stat(workspace)
                except Exception:  # noqa: BLE001 - evidence is best effort here
                    pass
                note = (
                    "The previous DSH session was lost. Do NOT blindly redo work. "
                    "Inspect the workspace and git diff first; continue from existing files. "
                    f"Changed files: {', '.join(files_before[:12]) or '(none)'}. "
                    f"Diff: {diff_before[:800] or '(clean)'}"
                )
                result = executor.run(
                    self.project,
                    step,
                    workspace,
                    producer,
                    session_id="",
                    gaps=previous_gaps,
                    resume_note=note,
                )
                executions += 1
                session_continued = False
                self.store.data.setdefault("session_recoveries", []).append(
                    {
                        "ts": now(),
                        "step": step.id,
                        "old_session": old_session,
                        "new_session": result.meta.get("session_id") or "",
                        "policy": policy,
                        "changed_files": files_before[:12],
                    }
                )
                self.store.log(
                    "session",
                    f"{step.id}: new DSH session after stale id"
                    + (f" ({result.meta.get('session_id')})" if result.meta.get("session_id") else ""),
                    step=step.id,
                )
        if result.meta.get("session_id"):
            self.store.data["dsh_session"] = result.meta["session_id"]
        for key in (
            "executor_calls",
            "judge_calls",
            "blocked_events",
            "input_tokens",
            "output_tokens",
            "cache_tokens",
            "total_tokens",
        ):
            self.store.data["stats"].setdefault(key, 0)
        self.store.data["stats"]["executor_calls"] += executions
        usage = result.meta.get("usage") or {}
        if usage:
            state["tokens_in"] = usage.get("input")
            state["tokens_out"] = usage.get("output")
            state["tokens_total"] = usage.get("total")
            self.store.data["stats"]["input_tokens"] += int(usage.get("input") or 0)
            self.store.data["stats"]["output_tokens"] += int(usage.get("output") or 0)
            self.store.data["stats"]["cache_tokens"] += int(usage.get("cache_read") or 0)
            self.store.data["stats"]["total_tokens"] += int(usage.get("total") or 0)
        if result.meta.get("raw"):
            suffix = "-recovered" if executions > 1 else ""
            (self.project.state_dir / f"raw-{step.id}-{producer}{suffix}.jsonl").write_text(
                result.meta["raw"], encoding="utf-8"
            )
        state["executor_exit"] = result.exit_code
        state["duration_s"] = round(result.duration_s, 1)
        state["session_continued"] = session_continued
        if result.error.startswith("MISSING_CREDENTIAL"):
            self.fatal = "کلید DEEPSEEK_API_KEY تنظیم نشده است؛ اجرای هارنس ممکن نیست"
        self.store.log(
            "executed",
            f"{step.id} exit={result.exit_code} in {result.duration_s:.1f}s",
            step=step.id,
        )

        checks = acceptance.run_checks(
            self.project, workspace, step, executor.placeholders(self.project, step, producer)
        )
        state["checks"] = checks
        files = evidence.changed_files(workspace)
        stats = evidence.diff_stat(workspace)
        self._write_evidence(step, attempt_id, result, checks, files, stats)
        record = {
            "attempt_id": attempt_id,
            "role": "producer",
            "ts": now(),
            "producer_attempts": producer,
            "producer_ok": bool(result.ok),
            "exit_code": result.exit_code,
            "duration_s": round(result.duration_s, 1),
            "mode": result.mode,
            "output": (result.output or "")[:6000],
            "error": result.error or "",
            "session_id": result.meta.get("session_id") or session,
            "session_continued": session_continued,
            "session_recovered": executions > 1,
            "checks": checks,
            "files": files[:20],
            "diff": stats[:2000],
            "usage": usage,
        }
        self.store.record_attempt(step.id, record)
        self._evaluate(step, result, checks, files, stats, record)

    def _write_evidence(self, step, attempt_id, result, checks, files, stats) -> None:
        """One immutable evidence directory per attempt, outside the model's claim."""
        import json as _json
        try:
            target = self.project.state_dir / "evidence" / step.id / attempt_id
            target.mkdir(parents=True, exist_ok=True)
            (target / "checks.json").write_text(
                _json.dumps(checks, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            (target / "diff.txt").write_text(str(stats or ""), encoding="utf-8")
            (target / "result.json").write_text(_json.dumps({
                "ok": bool(result.ok), "exit_code": result.exit_code,
                "mode": result.mode, "duration_s": result.duration_s,
                "error": result.error, "output": (result.output or "")[:20000],
                "session_id": result.meta.get("session_id"),
                "usage": result.meta.get("usage") or {},
            }, ensure_ascii=False, indent=2), encoding="utf-8")
            (target / "files.txt").write_text("\n".join(files or []), encoding="utf-8")
        except OSError:
            self.store.log("evidence", f"{step.id}: could not write evidence directory")

    def _review_existing(self, step) -> None:
        """Re-review the stored evidence of a producer attempt.

        This is the recovery path after a judge outage: the code was already
        produced and must not be produced again just to obtain a verdict.
        """
        state = self.store.step(step.id)
        record = dict(state.get("last_attempt") or {})
        if not record or not record.get("producer_ok"):
            self.store.transition(step.id, STEPS_PENDING, review_pending=False,
                                  finished_at=None, reason="no stored evidence")
            return
        self.store.transition(step.id, STEPS_RUNNING, review_pending=True,
                              started_at=now(), finished_at=None)
        workspace = self.project.workspace
        result = executor.ExecResult(
            ok=True,
            exit_code=int(record.get("exit_code") or 0),
            output=str(record.get("output") or ""),
            duration_s=float(record.get("duration_s") or 0.0),
            mode=str(record.get("mode") or ""),
            error="",
        )
        attempt_no = int(record.get("producer_attempts") or 1)
        checks = acceptance.run_checks(
            self.project, workspace, step, executor.placeholders(self.project, step, attempt_no)
        )
        files = evidence.changed_files(workspace)
        stats = evidence.diff_stat(workspace)
        record.update(
            review_only=True,
            review_started_at=now(),
            checks=checks,
            files=files[:20],
            diff=stats[:2000],
        )
        self.store.record_attempt(step.id, record)
        self.store.log("review", f"{step.id}: stored attempt {record.get('attempt_id')}")
        self._evaluate(step, result, checks, files, stats, record)

    def _evaluate(self, step, result, checks, files, stats, record: dict) -> bool | None:
        """Judge one attempt. None means 'unreviewed'; True/False is the verdict."""
        state = self.store.step(step.id)
        for key in ("executor_calls", "judge_calls", "blocked_events",
                    "input_tokens", "output_tokens", "cache_tokens", "total_tokens"):
            self.store.data["stats"].setdefault(key, 0)
        machine_ok = bool(checks) and all(check["ok"] for check in checks)
        failed = [c for c in checks if not c["ok"]]

        if not result.ok or not machine_ok:
            if not result.ok:
                gaps = [result.error or f"کد خروج {result.exit_code}"]
                reason = result.error or "اجرا با خطا تمام شد"
            elif not checks:
                gaps = ["این مرحله هیچ چک ماشینی ندارد"]
                reason = "چک ماشینی وجود ندارد"
            else:
                gaps = [f"{c['name']}: {c['detail'][:180]}" for c in failed][:3]
                reason = "بررسی‌های ماشینی قبول نشد"
            record.update(
                verdict="fail",
                confidence=1.0,
                reason=reason,
                gaps=gaps,
                machine_ok=False,
            )
            self._finish_attempt(step, record, False)
            return False

        verdict: dict = {}
        judge_error = None
        if self.judge.enabled:
            digest = evidence.build_digest(
                self.project.goal_text(),
                step,
                result,
                checks,
                files,
                stats,
                previews=evidence.file_previews(self.project.workspace, files),
                structure=evidence.file_structure(self.project.workspace, files),
                inventory=evidence.workspace_inventory(self.project.workspace),
                rules=docs.master_prompt(self.project),
            )
            attempt_no = int(record.get("producer_attempts") or 1)
            (self.project.state_dir / f"digest-{step.id}-{attempt_no}.txt").write_text(
                digest, encoding="utf-8"
            )
            verdict = self.judge.verdict(digest)
            self.store.data["stats"]["judge_calls"] = int(
                self.store.data["stats"].get("judge_calls") or 0
            ) + 1
            if verdict.get("verdict") == "pass" and verdict.get("gaps"):
                self.store.log("judged", f"{step.id}: pass but {len(verdict['gaps'])} gap(s) — asking again")
                again = self.judge.verdict(
                    digest,
                    note=(
                        "Your previous answer said verdict=pass but also listed gaps. "
                        "Answer consistently: if the gaps are real, verdict must be fail."
                    ),
                )
                self.store.data["stats"]["judge_calls"] += 1
                if "error" not in again:
                    verdict = again
            self.store.data["last_judge"] = {
                "ts": now(),
                "verdict": verdict.get("verdict") if "error" not in verdict else "error",
                "model": self.judge.model,
            }
            if "error" in verdict:
                judge_error = verdict
            else:
                self.store.log(
                    "judged",
                    f"{step.id}: {verdict['verdict']} ({verdict['confidence']:.2f})",
                    step=step.id,
                )
        else:
            verdict = {"verdict": "pass", "confidence": 1.0, "reason": "داور خاموش است", "gaps": []}

        judge_cfg = self.project.section("judge")
        require_model = bool(judge_cfg.get("require_model", True))
        if judge_error and require_model:
            detail = str(judge_error.get("error") or "judge unavailable")
            record.update(
                review_error=detail[:300],
                review_status="unreviewed",
                machine_ok=True,
            )
            self.store.record_attempt(step.id, record)
            self.store.transition(
                step.id,
                STEPS_UNREVIEWED,
                verdict="error",
                confidence=0.0,
                reason="داور در دسترس نبود — بدون بازبینی",
                gaps=[detail[:200]],
                review_pending=True,
                finished_at=None,
                blocked_reason="judge unavailable: " + detail[:180],
            )
            self.store.log("unreviewed", f"{step.id}: {detail[:200]}")
            self._record_attempt(step, self.store.step(step.id), result, files, False)
            return None

        passed, advisor_note = gate.decide(
            judge_cfg, result.ok and machine_ok, verdict, judge_error
        )
        human, human_reason = gate.needs_human(self.project, verdict)
        if human:
            record.update(
                verdict=verdict.get("verdict"), confidence=verdict.get("confidence"),
                reason=verdict.get("reason") or "", gaps=verdict.get("gaps") or [],
                passed=False, machine_ok=True, advisor=advisor_note,
                needs_human=True,
            )
            self.store.transition(
                step.id, STEPS_BLOCKED, blocked_reason=human_reason,
                verdict=verdict.get("verdict"), confidence=verdict.get("confidence"),
                reason=verdict.get("reason") or "", gaps=list(verdict.get("gaps") or []),
                review_pending=False, finished_at=now(), last_attempt=record,
            )
            self.store.record_attempt(step.id, record)
            self.store.log("needs_human", f"{step.id}: {human_reason}")
            return False
        state["advisor"] = advisor_note
        commit = None
        if passed and self.git_cfg.get("enabled", True):
            release_cfg = self.project.section("release")
            if release_cfg.get("quality_gate", False):
                from .release import ReleaseManager
                quality = ReleaseManager(self.project).quality_gate(step)
                if not quality.get("ok"):
                    passed = False
                    verdict = {
                        "verdict": "fail",
                        "confidence": 1.0,
                        "reason": "quality gate failed",
                        "gaps": [str(quality.get("reason") or "quality gate")],
                    }
            if passed:
                commit = evidence.commit_step(self.project.workspace, f"step {step.id}: {step.title}")
            if commit is None:
                passed = False
                verdict = {
                    "verdict": "fail",
                    "confidence": 1.0,
                    "reason": "ثبت گیت (commit) ناموفق بود",
                    "gaps": ["commit ناموفق بود — مرحله به‌عنوان موفق ثبت نشد"],
                }
        record.update(
            verdict=verdict.get("verdict"),
            confidence=verdict.get("confidence"),
            reason=verdict.get("reason") or "",
            gaps=verdict.get("gaps") or [],
            commit=commit,
            passed=bool(passed),
            machine_ok=True,
            advisor=advisor_note,
        )
        self._finish_attempt(step, record, bool(passed), verdict)
        return bool(passed)

    def _finish_attempt(self, step, record: dict, passed: bool, verdict: dict | None = None) -> None:
        state = self.store.step(step.id)
        producer = int(state.get("producer_attempts") or 0)
        review = int(state.get("review_attempts") or 0) + 1
        verdict = verdict or {}
        failed_checks = [
            f"{check.get('name')}: {check.get('detail')}"
            for check in (record.get("checks") or [])
            if not check.get("ok")
        ]
        reason = verdict.get("reason") or record.get("reason") or (
            failed_checks[0] if failed_checks else ""
        )
        gaps = list(verdict.get("gaps") or record.get("gaps") or failed_checks)
        status = STEPS_PASSED if passed else STEPS_FAILED
        fields = {
            "attempts": max(producer, review),
            "review_attempts": review,
            "review_pending": False,
            "finished_at": now(),
            "verdict": verdict.get("verdict") or ("pass" if passed else "fail"),
            "confidence": verdict.get("confidence"),
            "reason": reason,
            "gaps": gaps,
            "commit": record.get("commit"),
            "advisor": record.get("advisor") or [],
            "blocked_reason": "",
            "checks": list(record.get("checks") or []),
            "last_attempt": record,
        }
        self.store.transition(step.id, status, **fields)
        record.update(status=status, reviewed_at=now(), passed=bool(passed))
        self.store.record_attempt(step.id, record)
        if passed:
            self.store.data["current"] = None
            discovered = docs.parse_discovered(str(record.get("output") or ""))
            for item in discovered:
                self.store.data.setdefault("checklist_discovered", []).append(
                    {"text": item, "step": step.id, "ts": now()}
                )
            self.store.log("passed", f"{step.id} accepted" + (f" @{record.get('commit')}" if record.get("commit") else ""))
            for item in discovered:
                self.store.log("discovered", f"{step.id}: {item[:160]}")
        else:
            self.store.data["current"] = None
            self.store.log("failed", f"{step.id}: " + "; ".join(fields["gaps"])[:300])
        self._record_attempt(step, state, None, list(record.get("files") or []), passed)

    # ---------- follow-up rounds (bounded) ----------
    # ---------- follow-up rounds (bounded) ----------
    def _extend_with_followups(self) -> bool:
        """After the plan is done, turn AI-discovered items into new steps.

        Deliberately bounded: max_rounds / max_new_steps, and only for the real
        executor. A model that can invent unlimited steps is a budget bug.
        """
        cfg = self.project.section("followup")
        if not cfg.get("enabled"):
            return False
        if (self.exec_cfg.get("mode") or "").lower() != "dsh":
            self.store.log("followup", "skipped: only the dsh executor can plan follow-ups")
            return False
        rounds = int(self.store.data.get("followup_rounds") or 0)
        if rounds >= int(cfg.get("max_rounds", 1)):
            return False
        items = [i for i in (self.store.data.get("checklist_discovered") or []) if not i.get("consumed")]
        if not items:
            return False
        if self._over_budget():
            return False
        if not self._wait_if_paused():
            return False

        self.store.log("followup", f"round {rounds + 1}: planning from {len(items)} discovered item(s)")
        proposed = self._plan_followups([str(i.get("text")) for i in items], rounds + 1)
        if not proposed:
            self.store.log("followup", "planner proposed nothing; finishing")
            return False

        self._append_steps(proposed, rounds + 1)
        for item in items:
            item["consumed"] = True
        self.store.data["followup_rounds"] = rounds + 1
        self.store.save()
        # A follow-up changes the plan; it is a new draft until the human
        # approves the exact new file (plan hash).
        try:
            import json as _json
            from . import intake
            plan = _json.loads((self.project.dir / "plan.json").read_text(encoding="utf-8"))
            intake.register_plan(self.project, plan)
            self.store.set_phase("blocked", "follow-up plan needs human re-approval")
            self.store.log("followup", "plan changed; approval required before execution")
            return False
        except Exception:  # noqa: BLE001 - legacy projects without a mission keep running
            pass
        docs.changelog_entry(
            self.project,
            f"پیگیری خودکار — دور {rounds + 1}",
            [f"{len(proposed)} مرحلهٔ جدید از موارد کشف‌شده ساخته شد"]
            + [f"`{s['id']}` — {s['title']}" for s in proposed],
        )
        docs.write_checklist(self.project, self.steps, self.store)
        return True

    def _plan_followups(self, items: list[str], round_no: int) -> list[dict]:
        cfg = self.project.section("followup")
        max_new = max(1, int(cfg.get("max_new_steps", 3)))
        rules = docs.master_prompt(self.project)[:1200]
        existing = "\n".join(f"- {s.id}: {s.title}" for s in self.steps) or "- (none)"
        prompt = "\n".join(
            [
                "You are the PLANNER for a supervised project. The current plan is finished,",
                "but the executor reported leftover work. Propose follow-up steps that finish it.",
                "",
                f"PROJECT GOAL: {self.project.goal_text()[:800]}",
                "",
                f"PROJECT RULES:\n{rules}" if rules else "",
                "",
                "EXISTING STEPS (do not repeat them):",
                existing,
                "",
                "LEFTOVER WORK REPORTED BY THE EXECUTOR:",
                "\n".join(f"- {item}" for item in items[:8]),
                "",
                f"Propose at most {max_new} new steps. Each step must be executable in one turn",
                "and verifiable by machine checks.",
                "",
                "Return JSON only, exactly this shape:",
                '{"steps":[{"title":"...","instruction":"...","acceptance":["..."],',
                '"checks":[{"type":"file_exists","path":"..."}]}]}',
                "Allowed check types: file_exists(path), file_contains(path,pattern),",
                "command(run, [expect_exit]), git_scope(allow[]).",
                "If nothing is worth doing, return {\"steps\":[]}.",
                "Do not write code, do not explain, output JSON only.",
            ]
        )
        result = executor.run_prompt(
            self.project, prompt, timeout=float(cfg.get("planner_timeout_s", 300))
        )
        self.store.data["stats"].setdefault("executor_calls", 0)
        self.store.data["stats"]["executor_calls"] += 1
        usage = result.meta.get("usage") or {}
        if usage:
            self.store.data["stats"]["input_tokens"] += int(usage.get("input") or 0)
            self.store.data["stats"]["output_tokens"] += int(usage.get("output") or 0)
            self.store.data["stats"]["cache_tokens"] += int(usage.get("cache_read") or 0)
            self.store.data["stats"]["total_tokens"] += int(usage.get("total") or 0)
        if not result.ok:
            self.store.log("followup", f"planner failed: {result.error or result.exit_code}")
            return []
        from .ollama import _extract_json

        payload = _extract_json(result.output) or {}
        raw_steps = payload.get("steps") if isinstance(payload, dict) else None
        if not isinstance(raw_steps, list):
            self.store.log("followup", "planner output was not valid JSON steps")
            return []
        return self._validate_proposed(raw_steps, max_new, round_no)

    def _validate_proposed(self, raw_steps: list, max_new: int, round_no: int) -> list[dict]:
        valid_types = {"file_exists", "file_contains", "command", "git_scope"}
        out: list[dict] = []
        for index, raw in enumerate(raw_steps[:max_new]):
            if not isinstance(raw, dict):
                continue
            instruction = str(raw.get("instruction") or "").strip()
            title = str(raw.get("title") or "").strip() or (instruction[:48] if instruction else "")
            acceptance = [str(a).strip() for a in (raw.get("acceptance") or []) if str(a).strip()]
            if not instruction or not acceptance or not title:
                continue
            checks = [
                check
                for check in (raw.get("checks") or [])
                if isinstance(check, dict) and check.get("type") in valid_types
            ]
            if not checks:
                # A follow-up step without a machine check would auto-pass; refuse it.
                continue
            out.append(
                {
                    "id": f"f{round_no}-{index + 1}",
                    "title": title[:90],
                    "instruction": instruction,
                    "acceptance": acceptance[:4],
                    "checks": checks[:4],
                }
            )
        return out

    def _append_steps(self, proposed: list[dict], round_no: int) -> None:
        import json as _json

        path = self.project.plan_path
        data = _json.loads(path.read_text(encoding="utf-8"))
        steps = data.get("steps") or []
        used = {str(s.get("id")) for s in steps}
        for item in proposed:
            step_id = item["id"]
            while step_id in used:
                step_id = f"{step_id}x"
            used.add(step_id)
            steps.append(
                {
                    "id": step_id,
                    "title": item["title"],
                    "instruction": item["instruction"],
                    "acceptance": item["acceptance"],
                    "checks": item["checks"],
                    "notes": f"auto-followup round {round_no}",
                }
            )
        data["steps"] = steps
        path.write_text(_json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        self.plan_meta, self.steps = load_plan(self.project)
        self.store._reconcile(self.steps)
        self.store.save()
        self.store.log("followup", f"plan extended to {len(self.steps)} step(s)")

    # ---------- finish ----------
    def _record_attempt(self, step, state, result, files, passed: bool) -> None:
        """Write the attempt into CHANGELOG.md and refresh CHECKLIST.md."""
        try:
            status = state.get("status") or ("passed" if passed else "failed")
            bullets: list[str] = []
            if passed and state.get("commit"):
                bullets.append(f"کامیت: `{state['commit']}`")
            elif status == STEPS_UNREVIEWED:
                bullets.append("نتیجه: بدون بازبینی؛ شواهد برای بازبینی مجدد نگه داشته شد")
            elif not passed:
                bullets.append("نتیجه: رد شد؛ به مرحلهٔ بعد نرفت")
            if state.get("duration_s") is not None:
                line = f"زمان اجرا: {state['duration_s']}s"
                if state.get("tokens_total"):
                    line += f" | توکن: {state['tokens_total']:,}"
                bullets.append(line)
            if files:
                bullets.append("فایل‌های تغییریافته: " + ", ".join(f"`{f}`" for f in files[:6]))
            if state.get("verdict"):
                bullets.append(f"حکم داور: {state['verdict']} (اطمینان {state.get('confidence')})")
            if state.get("reason"):
                bullets.append(f"یادداشت داور: {str(state['reason'])[:200]}")
            for gap in (state.get("gaps") or [])[:3]:
                bullets.append(f"ایراد: {str(gap)[:200]}")
            label = (
                "قبول" if passed
                else "بدون بازبینی" if status == STEPS_UNREVIEWED
                else "رد"
            )
            heading = (
                f"{step.id} «{step.title}» — "
                f"{label} در تلاش {state.get('attempts', 0)}"
            )
            docs.changelog_entry(self.project, heading, bullets)
            docs.write_checklist(self.project, self.steps, self.store)
        except Exception:  # noqa: BLE001 - documents must never break the loop
            pass

    def _finish(self, phase: str, message: str) -> None:
        self.store.data["finished_at"] = now()
        self.store.set_phase(phase, message)
        self.store.log("phase", f"{phase}: {message}")

    def _write_report(self) -> None:
        try:
            lines = ["# گزارش نهایی نظارت", ""]
            lines.append(f"پروژه: {self.project.name}")
            lines.append(f"وضعیت: {self.store.data['phase']}")
            lines.append(f"پیام: {self.store.data.get('message', '')}")
            counts = self.store.counts()
            lines.append(
                f"مراحل: {counts['total']} | قبول {counts['passed']} | رد {counts['failed']} "
                f"| متوقف {counts['blocked']} | بدون بازبینی {counts.get('unreviewed', 0)} "
                f"| باقی {counts['pending']}"
            )
            stats = self.store.data["stats"]
            lines.append(
                f"اجراها: {stats['executor_calls']} | داوریها: {stats['judge_calls']} "
                f"| زمان: {(self.meta()['elapsed_s'] // 60)} دقیقه"
            )
            if stats.get("total_tokens"):
                lines.append(
                    f"توکن مصرفی هارنس: {stats.get('total_tokens', 0):,} کل "
                    f"({stats.get('input_tokens', 0):,} ورودی، {stats.get('cache_tokens', 0):,} کش، "
                    f"{stats.get('output_tokens', 0):,} خروجی)"
                )
            lines.append("")
            lines.append("| مرحله | عنوان | وضعیت | تلاش | حکم | یادداشت |")
            lines.append("|---|---|---|---|---|---|")
            for step in self.steps:
                st = self.store.step(step.id)
                note = (st.get("reason") or "; ".join(st.get("gaps") or [])).replace("|", "/")[:90]
                commit = st.get("commit") or ""
                if commit:
                    note = f"{note} ({commit})"
                lines.append(
                    f"| {step.id} | {step.title[:40]} | {st['status']} | {st['attempts']} | "
                    f"{st.get('verdict') or '-'} | {note} |"
                )
            path = self.project.state_dir / "report.md"
            path.write_text("\n".join(lines), encoding="utf-8")
            docs.write_checklist(self.project, self.steps, self.store)
            stats = self.store.data["stats"]
            docs.changelog_entry(
                self.project,
                f"پایان اجرا — {PHASE_FA_NAME.get(self.store.data['phase'], self.store.data['phase'])}",
                [
                    f"پیام: {self.store.data.get('message') or '-'}",
                    f"مراحل: {counts['passed']}/{counts['total']} قبول",
                    f"اجراها: {stats['executor_calls']} | داوری‌ها: {stats['judge_calls']} "
                    f"| توکن: {stats.get('total_tokens', 0):,}",
                    f"گزارش: `state/report.md`",
                ],
            )
        except Exception:  # noqa: BLE001 - reporting must never break the run
            pass


def load_supervisor(name: str) -> Supervisor:
    return Supervisor(Project(name))
