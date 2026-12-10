"""One supervisor tick, without executing the step.

The step is executed *by the agent* (inside its session). This module audits
what happened, updates the state, and writes the single next instruction:

    read state -> machine checks -> judge -> decide -> update -> NEXT-ACTION.md

That is one application of f. Repeating it until no step is pending is f(f(x)).
"""

from __future__ import annotations

import json
import os
from types import SimpleNamespace

from . import acceptance, activity, docs, evidence, executor, gate, preflight
from .ollama import Judge
from .plan import load_plan
from .state import STEPS_BLOCKED, STEPS_FAILED, STEPS_PASSED, STEPS_UNREVIEWED, Store, now


def _pseudo_result(project):
    """Evidence container for a tick: the work was done by the session, not here."""
    return SimpleNamespace(mode="session", exit_code=0, duration_s=0.0, ok=True, output="")


def next_action_text(step, state: dict, checks: list[dict], passed: bool) -> str:
    lines = ["# دستور بعدی", ""]
    if passed:
        lines += ["مرحلهٔ قبلی قبول شد. ", ""]
    lines += [f"## مرحله: {step.id} — {step.title}", "", step.instruction, "", "### معیارهای قبولی"]
    lines += [f"- {item}" for item in step.acceptance]
    if checks:
        lines += ["", "### چک‌های ماشینی که اجرا می‌شوند"]
        lines += [f"- {c['type']}: {c.get('path') or c.get('run') or ''}" for c in step.checks]
    gaps = state.get("gaps") or []
    if gaps:
        lines += ["", "### ایرادهایی که باید برطرف شوند"]
        lines += [f"- {gap}" for gap in gaps]
    advisor = state.get("advisor") or []
    if advisor:
        lines += ["", "### توصیهٔ داور (غیرمسدودکننده)"]
        lines += [f"- {item}" for item in advisor]
    lines += [
        "",
        "---",
        "پس از انجام، همان فایل‌ها را در پوشهٔ کاری تغییر بده؛ ناظر خودش بررسی می‌کند.",
    ]
    return "\n".join(lines)


def tick(
    project,
    dry: bool = False,
    judge_enabled: bool = True,
    use_judge: bool = True,
    lock: bool = True,
) -> dict:
    """One review tick.

    A project lock is acquired before any state write. The lock is released in
    a finally block, and `busy` is cleared only by the owner run id.
    """
    import uuid

    from .locks import ProjectBusy, ProjectLockManager

    _, steps = load_plan(project)
    manager = ProjectLockManager(root=getattr(project, "root", None))
    handle = None
    run_id = uuid.uuid4().hex
    if lock:
        try:
            handle = manager.acquire(project, mode="loop", run_id=run_id)
        except ProjectBusy as exc:
            return {
                "busy": True,
                "step": "",
                "title": "",
                "machine_ok": None,
                "checks": [],
                "verdict": None,
                "passed": False,
                "blocked_by": "project_busy",
                "error": str(exc),
                "message": str(exc),
            }
        run_id = handle.run_id
    store = None
    try:
        store = Store(project.state_dir, project.name, project.goal_text(), steps)
        if handle is not None and not dry:
            store.set_busy(
                {
                    "project": project.name,
                    "run_id": run_id,
                    "pid": os.getpid(),
                    "mode": "loop",
                    "started_at": now(),
                    "lease_s": manager.lease_s,
                    "owner": handle.meta,
                }
            )
            store.log("lock", f"loop {run_id} acquired project lock")
        if not dry and project.section("git").get("enabled", True):
            evidence.ensure_repo(project.workspace, project.section("git"))

        from . import intake as intake_mod

        block = intake_mod.gate(project)
        if block and not dry:
            store.set_phase("blocked", block)
            store.log("approval", block)
            return {
                "blocked": True,
                "step": "",
                "title": "",
                "message": block,
                "blocked_by": "approval",
            }

        current = None
        for step in steps:
            if store.step(step.id)["status"] != STEPS_PASSED:
                current = step
                break
        if current is None:
            if not dry:
                store.set_phase("done", "همهٔ مراحل قبول شدند")
            return {"done": True, "message": "همهٔ مراحل قبول شده‌اند"}
        waiting = store.step(current.id)
        if waiting["status"] == STEPS_BLOCKED:
            return {
                "blocked": True,
                "step": current.id,
                "title": current.title,
                "message": waiting.get("blocked_reason")
                or "این مرحله قبلاً متوقف شده؛ نیاز به تصمیم انسان دارد",
            }

        judge_cfg = project.section("judge")
        judge_enabled = judge_cfg.get("enabled", True)
        require_model = bool(judge_cfg.get("require_model", True))
        if use_judge and judge_enabled:
            ready, detail = preflight.check(judge_cfg, use_judge=True)
            if not ready:
                action = preflight.write_action(
                    project, current.id, current.title, detail, preview=dry
                )
                if not dry:
                    store.transition(
                        current.id,
                        STEPS_UNREVIEWED,
                        reason="داور در دسترس نبود — بدون بازبینی",
                        verdict="error",
                        confidence=0.0,
                        gaps=[str(detail)[:200]],
                        review_pending=True,
                        finished_at=None,
                        blocked_reason="judge unavailable: " + str(detail)[:180],
                    )
                    store.log("preflight", f"{current.id}: {str(detail)[:200]}")
                return {
                    "step": current.id,
                    "title": current.title,
                    "machine_ok": None,
                    "checks": [],
                    "verdict": None,
                    "passed": False,
                    "blocked_by": "judge_unavailable",
                    "unreviewed": True,
                    "error": str(detail)[:200],
                    "action_file": str(action),
                }

        if not dry and store.data.get("phase") in {None, "", "idle"}:
            store.set_phase("running", "")

        state = store.step(current.id)
        review_no = int(state.get("review_attempts") or 0) + 1
        if not dry:
            activity.note("tick_start", f"{current.id} review {review_no}")
        values = executor.placeholders(project, current, review_no)
        checks = acceptance.run_checks(project, project.workspace, current, values)
        machine_ok = bool(checks) and all(check["ok"] for check in checks)
        if not machine_ok and not dry:
            activity.note(
                "checks_failed",
                f"{current.id}: {sum(1 for c in checks if not c['ok'])} check(s) failed",
                ok=False,
            )
        files = evidence.changed_files(project.workspace)

        advisor_mode = judge_cfg.get("mode", "advisor") == "advisor"
        verdict = None
        judge_error = None
        if not use_judge or not judge_enabled:
            if not dry:
                activity.note("judge_skipped", "judge disabled or use_judge=false")
        if machine_ok and use_judge and judge_enabled:
            digest = evidence.build_digest(
                project.goal_text(),
                current,
                _pseudo_result(project),
                checks,
                files,
                evidence.diff_stat(project.workspace),
                previews=evidence.file_previews(project.workspace, files),
                structure=evidence.file_structure(project.workspace, files),
                inventory=evidence.workspace_inventory(project.workspace),
                rules=docs.master_prompt(project),
            )
            (project.state_dir / f"loop-digest-{current.id}.txt").write_text(digest, encoding="utf-8")
            verdict = Judge(judge_cfg).verdict(digest)
            if verdict.get("verdict") == "pass" and verdict.get("gaps"):
                again = Judge(judge_cfg).verdict(
                    digest,
                    note=(
                        "Your previous answer said verdict=pass but also listed gaps. "
                        "The VERIFIED FACTS say the criteria are met. "
                        "Answer consistently: pass with empty gaps, or fail."
                    ),
                )
                if "error" not in again:
                    verdict = again
            if "error" in verdict:
                judge_error = verdict
                verdict = None

        if judge_error and not advisor_mode:
            action = "\n".join(
                [
                    "# داور در دسترس نیست",
                    "",
                    f"مرحلهٔ {current.id} آمادهٔ داوری است، ولی اولاما پاسخ نداد:",
                    f"`{str(judge_error['error'])[:300]}`",
                    "",
                    "اتصال را بررسی کن (ollama در حال اجرا باشد) و بعد دوباره:",
                    f"`python -m supervisor loop --project {project.name}`",
                ]
            )
            (project.state_dir / "NEXT-ACTION.md").write_text(action, encoding="utf-8")
            store.log("loop", f"{current.id}: judge unavailable (gate mode)")
            return {
                "step": current.id,
                "title": current.title,
                "machine_ok": machine_ok,
                "checks": checks,
                "verdict": None,
                "passed": False,
                "blocked_by": "judge_unavailable",
                "error": str(judge_error["error"])[:200],
                "action_file": str(project.state_dir / "NEXT-ACTION.md"),
            }

        if judge_error and advisor_mode and require_model:
            detail = str(judge_error.get("error") or "judge unavailable")
            action = preflight.write_action(project, current.id, current.title, detail, preview=dry)
            if not dry:
                store.transition(
                    current.id,
                    STEPS_UNREVIEWED,
                    reason="داور در دسترس نبود — بدون بازبینی",
                    verdict="error",
                    confidence=0.0,
                    gaps=[detail[:200]],
                    review_pending=True,
                    finished_at=None,
                    blocked_reason="judge unavailable: " + detail[:180],
                )
                store.log("unreviewed", f"{current.id}: {detail[:200]}")
            return {
                "step": current.id,
                "title": current.title,
                "machine_ok": machine_ok,
                "checks": checks,
                "verdict": None,
                "passed": False,
                "blocked_by": "judge_unavailable",
                "unreviewed": True,
                "error": detail[:200],
                "action_file": str(action),
            }

        passed, advisor_note = gate.decide(judge_cfg, machine_ok, verdict, judge_error)
        human, human_reason = gate.needs_human(project, verdict)
        if human:
            passed = False
            verdict = {
                **(verdict or {}),
                "verdict": "fail",
                "reason": human_reason,
                "gaps": list((verdict or {}).get("gaps") or [human_reason]),
            }
        summary = {
            "step": current.id,
            "title": current.title,
            "machine_ok": machine_ok,
            "checks": checks,
            "verdict": verdict,
            "passed": passed,
            "advisor": advisor_note,
            "needs_human": human,
            "dry": dry,
        }

        if dry:
            action = next_action_text(current, state, checks, passed=False)
            (project.state_dir / "NEXT-ACTION.preview.md").write_text(action, encoding="utf-8")
            summary["action_file"] = str(project.state_dir / "NEXT-ACTION.preview.md")
            return summary

        git_enabled = bool(project.section("git").get("enabled", False))
        commit = None
        if passed and git_enabled:
            commit = evidence.commit_step(project.workspace, f"step {current.id}: {current.title}")
            if commit is None:
                passed = False
                verdict = {
                    "verdict": "fail",
                    "confidence": 1.0,
                    "reason": "ثبت گیت (commit) ناموفق بود",
                    "gaps": ["commit ناموفق بود — مرحله به‌عنوان موفق ثبت نشد"],
                }
        gaps: list[str] = []
        if not passed:
            if not machine_ok:
                gaps = (
                    ["این مرحله هیچ چک ماشینی ندارد"]
                    if not checks
                    else [f"{c['name']}: {c['detail'][:160]}" for c in checks if not c["ok"]][:3]
                )
            elif commit is None and git_enabled and verdict and verdict.get("verdict") == "pass":
                gaps = ["ثبت گیت (commit) ناموفق بود — مرحله به‌عنوان موفق ثبت نشد"]
            elif verdict:
                gaps = list(verdict.get("gaps") or [])[:3]
            elif not gaps:
                gaps = ["بازبینی قبول نشد"]
        max_allowed = int(project.section("limits").get("max_attempts_per_step", 2))
        producer = int(state.get("producer_attempts") or 0)
        review = review_no
        status = STEPS_PASSED if passed else (
            STEPS_BLOCKED if human or review >= max(1, max_allowed) else STEPS_FAILED
        )
        blocked_reason = (
            human_reason if human
            else f"max review attempts reached ({max_allowed})" if status == STEPS_BLOCKED else ""
        )
        fields = {
            "attempts": max(producer, review),
            "review_attempts": review,
            "review_pending": False,
            "finished_at": now(),
            "verdict": (verdict or {}).get("verdict") or ("fail" if not passed else "pass"),
            "confidence": (verdict or {}).get("confidence"),
            "reason": (verdict or {}).get("reason") or ("بررسی ماشینی قبول شد" if passed else (
                (gaps[0] if gaps else "چک ماشینی رد شد")
            )),
            "gaps": gaps,
            "commit": commit,
            "advisor": advisor_note if passed else [],
            "blocked_reason": blocked_reason,
        }
        store.transition(current.id, status, **fields)
        record = {
            "attempt_id": f"r-{uuid.uuid4().hex[:10]}",
            "role": "review",
            "ts": now(),
            "review_attempts": review,
            "machine_ok": machine_ok,
            "checks": checks,
            "files": files[:20],
            "verdict": (verdict or {}).get("verdict"),
            "passed": bool(passed),
            "commit": commit,
            "status": status,
        }
        store.record_attempt(current.id, record)
        if passed:
            store.data["current"] = None
            upcoming = next((s for s in steps if store.step(s.id)["status"] != STEPS_PASSED), None)
            if upcoming is None:
                store.set_phase("done", "همهٔ مراحل قبول شدند")
                action = "# دستور بعدی\n\nتمام شد — همهٔ مراحل قبول شدند.\n"
            else:
                action = next_action_text(upcoming, store.step(upcoming.id), [], passed=True)
        else:
            action = next_action_text(current, state, checks, passed=False)
        (project.state_dir / "NEXT-ACTION.md").write_text(action, encoding="utf-8")
        docs.write_checklist(project, steps, store)
        docs.changelog_entry(
            project,
            f"{current.id} «{current.title}» — {'قبول' if passed else 'رد'} (حلقه)",
            [
                f"چک ماشینی: {'قبول' if machine_ok else 'رد'}",
                f"داور: {(verdict or {}).get('verdict', '—')}",
                f"وضعیت: {status}",
            ],
        )
        store.log("loop", f"{current.id} -> {status}")
        summary.update(
            {
                "passed": passed,
                "advisor": advisor_note,
                "status": status,
                "action_file": str(project.state_dir / "NEXT-ACTION.md"),
            }
        )
        return summary
    finally:
        if store is not None and handle is not None:
            try:
                store.log("lock", f"loop {run_id} released project lock")
                store.clear_busy(run_id)
            except Exception:  # noqa: BLE001
                pass
        if handle is not None:
            handle.release()


def render(summary: dict) -> str:
    if summary.get("busy"):
        return (
            "⏳ پروژه همین حالا توسط یک اجرای دیگر در حال استفاده است.\n"
            f"{summary.get('message', '')}\n"
            "این tick انجام نشد؛ هیچ وضعیت یا fingerprintی مصرف نشد."
        )
    if summary.get("done"):
        return "✓ همهٔ مراحل قبول شده‌اند — کاری نمانده."
    if summary.get("blocked"):
        return (
            f"⛔ مرحلهٔ {summary['step']} ({summary['title']}) متوقف است.\n"
            f"{summary.get('message', '')}\n"
            "برای ادامه: مشکل را برطرف کن، سپس:\n"
            f"  python -m supervisor retry --project <نام> --step {summary['step']}\n"
            "یا بدون --step برای بازگشایی همهٔ مراحل متوقف."
        )
    if summary.get("blocked_by") == "judge_unavailable":
        machine = summary.get("machine_ok")
        machine_text = "—" if machine is None else ("✓ قبول" if machine else "✗ رد")
        return (
            f"مرحله: {summary['step']} — {summary['title']}\n"
            f"چک ماشینی: {machine_text}\n"
            "داور در دسترس نیست (اتصال/مدل اولاما) — مرحله بدون بازبینی ماند و تلاش مصرف نشد.\n"
            f"خطا: {summary.get('error', '')}\n"
            "برای رفع: ollama list و python -m supervisor doctor --project <نام>"
        )
    lines = [
        f"مرحله: {summary['step']} — {summary['title']}",
        "چک ماشینی: " + ("✓ قبول" if summary["machine_ok"] else "✗ رد"),
    ]
    for check in summary["checks"]:
        lines.append(f"   {'✓' if check['ok'] else '✗'} {check['name']}: {check['detail'][:120]}")
    verdict = summary.get("verdict")
    if verdict:
        lines.append(
            f"داور: {verdict.get('verdict')} ({float(verdict.get('confidence') or 0):.2f})"
            + (" | " + "; ".join(verdict.get("gaps") or []) if verdict.get("gaps") else "")
        )
    lines.append("نتیجه: " + ("قبول" if summary["passed"] else "رد"))
    if summary.get("advisor"):
        lines.append("توصیهٔ داور (غیرمسدودکننده): " + "; ".join(summary["advisor"]))
    lines.append("دستور بعدی: " + summary.get("action_file", "—"))
    return "\n".join(lines)
