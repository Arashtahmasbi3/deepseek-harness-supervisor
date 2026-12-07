"""The supervised loop. Code owns the control plane; models only decide pass/fail."""

from __future__ import annotations

import threading
import time
from datetime import datetime
from pathlib import Path

from . import docs, evidence, executor, gate, preflight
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
    def __init__(self, project: Project):
        self.project = project
        project.ensure_dirs()
        self.plan_meta, self.steps = load_plan(project)
        errors = validate(project, self.steps)
        if errors:
            raise SystemExit("plan invalid:\n  - " + "\n  - ".join(errors))
        self.store = Store(project.state_dir, project.name, project.goal_text(), self.steps)
        self.judge = Judge(project.section("judge"))
        self.exec_cfg = project.section("executor")
        self.limits = project.section("limits")
        self.git_cfg = project.section("git")
        self.pause_flag = threading.Event()
        self.abort_flag = threading.Event()
        self.t0: float | None = None
        self.session_id = f"supervisor-{project.name}"
        self.fatal = ""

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
    def run(self) -> None:
        self.t0 = time.monotonic()
        self.store.data["started_at"] = self.store.data.get("started_at") or now()
        self.store.set_phase("running", "")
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
                self._write_report()
                return
            # The judge is back: reopen steps that were left unreviewed by an
            # earlier infrastructure failure so they can be reviewed now.
            reopened = False
            for step in self.steps:
                state = self.store.step(step.id)
                if state["status"] == STEPS_UNREVIEWED:
                    state["status"] = STEPS_PENDING
                    state["reason"] = ""
                    state["gaps"] = []
                    state["finished_at"] = None
                    reopened = True
            if reopened:
                self.store.save()
                self.store.log("preflight", "reopened unreviewed step(s) after judge recovery")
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
        try:
            self._loop()
        except Exception as exc:  # noqa: BLE001 - surface, never lose the ledger
            self.store.log("error", f"supervisor crashed: {exc}")
            self.store.set_phase("error", f"خطای اجرایی: {exc}")
            raise
        finally:
            self._write_report()
            self.store.save()

    def _loop(self) -> None:
        while True:
            if not self._run_steps():
                return
            if not self._extend_with_followups():
                break
        self._finish("done", "همه مراحل تأیید شدند")

    def _run_steps(self) -> bool:
        for step in self.steps:
            state = self.store.step(step.id)
            if state["status"] == STEPS_PASSED:
                continue
            if state["status"] == STEPS_UNREVIEWED:
                self._finish("blocked", "داور در دسترس نیست — مرحله بدون بازبینی است")
                return False
            if self._over_budget():
                return False
            while state["attempts"] < int(self.limits.get("max_attempts_per_step", 2)):
                if not self._wait_if_paused():
                    return False
                self._attempt(step)
                state = self.store.step(step.id)
                if state["status"] == STEPS_UNREVIEWED:
                    self._finish("blocked", "داور در دسترس نیست — مرحله بدون بازبینی است")
                    return False
                if self.fatal:
                    self._finish("error", self.fatal)
                    return False
                if state["status"] == STEPS_PASSED:
                    break
            if self.store.step(step.id)["status"] != STEPS_PASSED:
                self.store.step(step.id)["status"] = STEPS_BLOCKED
                self.store.data["stats"]["blocked_events"] += 1
                self.store.save()
                self.store.log("blocked", f"{step.id} needs a human decision")
                self._finish("blocked", f"مرحله {step.id} پس از تلاشهای مجاز تأیید نشد")
                return False
        return True

    def _wait_if_paused(self) -> bool:
        while self.pause_flag.is_set() and not self.abort_flag.is_set():
            time.sleep(0.4)
        return not self.abort_flag.is_set()

    def _over_budget(self) -> bool:
        elapsed_min = (time.monotonic() - (self.t0 or time.monotonic())) / 60
        stats = self.store.data["stats"]
        checks = [
            (elapsed_min > float(self.limits.get("max_total_minutes", 120)), "زمان مجاز تمام شد"),
            (stats["executor_calls"] >= int(self.limits.get("max_executor_calls", 60)), "سقف اجراها تمام شد"),
            (stats["judge_calls"] >= int(self.limits.get("max_judge_calls", 60)), "سقف داوریها تمام شد"),
        ]
        for hit, message in checks:
            if hit:
                self._finish("error", message)
                return True
        return False

    # ---------- one attempt ----------
    def _attempt(self, step) -> None:
        state = self.store.step(step.id)
        previous_gaps = list(state.get("gaps") or [])
        state["attempts"] += 1
        state["status"] = STEPS_RUNNING
        state["started_at"] = now()
        state["finished_at"] = None
        state["gaps"] = []
        state["checks"] = []
        self.store.data["current"] = step.id
        self.store.save()
        self.store.log("attempt", f"{step.id} attempt {state['attempts']}", step=step.id)

        workspace = self.project.workspace
        mode = (self.exec_cfg.get("mode") or "script").lower()
        session = ""
        if mode == "dsh" and self.exec_cfg.get("session_mode") == "per_project":
            session = self.store.data.get("dsh_session") or ""
        result = executor.run(
            self.project,
            step,
            workspace,
            int(state["attempts"]),
            session_id=session,
            gaps=previous_gaps,
        )
        if result.meta.get("session_id"):
            self.store.data["dsh_session"] = result.meta["session_id"]
        self.store.data["stats"]["executor_calls"] += 1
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
            (self.project.state_dir / f"raw-{step.id}-{state['attempts']}.jsonl").write_text(
                result.meta["raw"], encoding="utf-8"
            )
        state["executor_exit"] = result.exit_code
        state["duration_s"] = round(result.duration_s, 1)
        if result.error.startswith("MISSING_CREDENTIAL"):
            self.fatal = "کلید DEEPSEEK_API_KEY تنظیم نشده است؛ اجرای هارنس ممکن نیست"
        self.store.log(
            "executed",
            f"{step.id} exit={result.exit_code} in {result.duration_s:.1f}s",
            step=step.id,
        )

        checks = evidence.run_checks(
            workspace, step, executor.placeholders(self.project, step, int(state["attempts"]))
        )
        state["checks"] = checks
        machine_ok = all(check["ok"] for check in checks)
        files = evidence.changed_files(workspace)
        stats = evidence.diff_stat(workspace)

        verdict: dict = {}
        judge_error = None
        if not result.ok:
            verdict = {
                "verdict": "fail",
                "confidence": 1.0,
                "reason": result.error or "اجرا با خطا تمام شد",
                "gaps": [result.error or f"کد خروج {result.exit_code}"],
            }
        elif not machine_ok:
            failed = [c for c in checks if not c["ok"]]
            verdict = {
                "verdict": "fail",
                "confidence": 1.0,
                "reason": "بررسیهای ماشینی قبول نشد",
                "gaps": [f"{c['name']}: {c['detail'][:180]}" for c in failed][:3],
            }
        elif self.judge.enabled:
            digest = evidence.build_digest(
                self.project.goal_text(),
                step,
                result,
                checks,
                files,
                stats,
                previews=evidence.file_previews(workspace, files),
                structure=evidence.file_structure(workspace, files),
                rules=docs.master_prompt(self.project),
            )
            (self.project.state_dir / f"digest-{step.id}-{state['attempts']}.txt").write_text(
                digest, encoding="utf-8"
            )
            verdict = self.judge.verdict(digest)
            self.store.data["stats"]["judge_calls"] += 1
            if verdict.get("verdict") == "pass" and verdict.get("gaps"):
                # The judge contradicted itself: accepted, yet listed missing items.
                # One free local re-ask is cheaper than a wrong acceptance.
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
                verdict = {"verdict": "error", "confidence": 0.0, "reason": "داور در دسترس نبود", "gaps": []}
            else:
                self.store.log(
                    "judged",
                    f"{step.id}: {verdict['verdict']} ({verdict['confidence']:.2f})",
                    step=step.id,
                )
        else:
            verdict = {"verdict": "pass", "confidence": 1.0, "reason": "داور خاموش است", "gaps": []}

        passed, advisor_note = gate.decide(
            self.project.section("judge"), result.ok and machine_ok, verdict, judge_error
        )
        state["advisor"] = advisor_note

        judge_cfg = self.project.section("judge")
        require_model = bool(judge_cfg.get("require_model", True))
        if judge_error and require_model:
            detail = str(judge_error.get("error") or "judge unavailable")
            state["status"] = STEPS_UNREVIEWED
            state["verdict"] = "error"
            state["confidence"] = 0.0
            state["reason"] = "داور در دسترس نبود — بدون بازبینی"
            state["gaps"] = [detail[:200]]
            state["finished_at"] = now()
            self.store.save()
            self.store.log("unreviewed", f"{step.id}: {detail[:200]}")
            self._record_attempt(step, state, result, files, False)
            return

        state["verdict"] = verdict.get("verdict")
        state["confidence"] = verdict.get("confidence")
        state["reason"] = verdict.get("reason") or ""
        state["gaps"] = verdict.get("gaps") or []
        state["finished_at"] = now()

        commit = None
        if passed and self.git_cfg.get("enabled", True):
            commit = evidence.commit_step(workspace, f"step {step.id}: {step.title}")
            if commit is None:
                # A step that cannot be recorded is not a passing step.
                passed = False
                state["verdict"] = "fail"
                state["reason"] = "ثبت گیت (commit) ناموفق بود"
                state["gaps"] = ["commit ناموفق بود — مرحله به‌عنوان موفق ثبت نشد"]
        if passed:
            state["commit"] = commit or None
            state["status"] = STEPS_PASSED
            self.store.data["current"] = None
            discovered = docs.parse_discovered(result.output)
            for item in discovered:
                self.store.data.setdefault("checklist_discovered", []).append(
                    {"text": item, "step": step.id, "ts": now()}
                )
            self.store.save()
            self.store.log("passed", f"{step.id} accepted" + (f" @{commit}" if commit else ""))
            for item in discovered:
                self.store.log("discovered", f"{step.id}: {item[:160]}")
        else:
            state["status"] = STEPS_FAILED
            self.store.save()
            self.store.log("failed", f"{step.id}: " + "; ".join(state["gaps"])[:300])

        self._record_attempt(step, state, result, files, passed)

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
            bullets: list[str] = []
            if passed and state.get("commit"):
                bullets.append(f"کامیت: `{state['commit']}`")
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
            heading = (
                f"{step.id} «{step.title}» — "
                f"{'قبول' if passed else 'رد'} در تلاش {state['attempts']}"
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
