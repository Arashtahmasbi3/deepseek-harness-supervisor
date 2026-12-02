"""One supervisor tick, without executing the step.

The step is executed *by the agent* (inside its session). This module audits
what happened, updates the state, and writes the single next instruction:

    read state -> machine checks -> judge -> decide -> update -> NEXT-ACTION.md

That is one application of f. Repeating it until no step is pending is f(f(x)).
"""

from __future__ import annotations

import json
from types import SimpleNamespace

from . import docs, evidence, executor
from .ollama import Judge
from .plan import load_plan
from .state import STEPS_BLOCKED, STEPS_FAILED, STEPS_PASSED, Store, now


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


def tick(project, dry: bool = False, judge_enabled: bool = True, use_judge: bool = True) -> dict:
    _, steps = load_plan(project)
    store = Store(project.state_dir, project.name, project.goal_text(), steps)
    if not dry and project.section("git").get("enabled", True):
        evidence.ensure_repo(project.workspace, project.section("git"))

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
            "message": "این مرحله قبلاً متوقف شده؛ نیاز به تصمیم انسان دارد",
        }
    if not dry and store.data.get("phase") in {None, "", "idle"}:
        store.set_phase("running", "")

    state = store.step(current.id)
    values = executor.placeholders(project, current, int(state["attempts"]) + 1)
    checks = evidence.run_checks(project.workspace, current, values)
    state["checks"] = checks
    machine_ok = bool(checks) and all(check["ok"] for check in checks)

    judge_cfg = project.section("judge")
    advisor_mode = judge_cfg.get("mode", "advisor") == "advisor"
    verdict = None
    judge_error = None
    if machine_ok and use_judge and judge_cfg.get("enabled", True):
        files = evidence.changed_files(project.workspace)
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
        # In gate mode an unavailable judge blocks (infrastructure failure, not
        # a work failure): do not consume an attempt, tell the operator.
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
        store.log("loop", f"{current.id}: judge unavailable")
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

    advisor_note = []
    if advisor_mode:
        # Machine checks are the gate. Ollama only advises: a negative verdict
        # on green checks is recorded as a note, never as a rejection, and an
        # unavailable judge never blocks progress.
        passed = machine_ok
        if judge_error:
            advisor_note = ["داور در دسترس نبود — مرحله فقط با چک ماشینی سنجیده شد"]
        elif machine_ok and verdict and verdict.get("verdict") != "pass":
            advisor_note = (verdict.get("gaps") or [str(verdict.get("reason"))])[:3]
    else:
        min_conf = float(judge_cfg.get("min_confidence", 0.5))
        passed = machine_ok and (
            verdict is None
            or (
                verdict.get("verdict") == "pass"
                and float(verdict.get("confidence") or 0) >= min_conf
                and not verdict.get("gaps")
            )
        )

    summary = {
        "step": current.id,
        "title": current.title,
        "machine_ok": machine_ok,
        "checks": checks,
        "verdict": verdict,
        "passed": passed,
        "advisor": advisor_note,
        "dry": dry,
    }

    if dry:
        action = next_action_text(current, state, checks, passed=False)
        (project.state_dir / "NEXT-ACTION.preview.md").write_text(action, encoding="utf-8")
        summary["action_file"] = str(project.state_dir / "NEXT-ACTION.preview.md")
        return summary

    state["attempts"] = int(state["attempts"]) + 1
    state["finished_at"] = now()
    git_enabled = bool(project.section("git").get("enabled", False))
    commit = None
    if passed and git_enabled:
        commit = evidence.commit_step(project.workspace, f"step {current.id}: {current.title}")
        if commit is None:
            # A step that cannot be recorded is not a passing step.
            passed = False
    if passed:
        state["commit"] = commit
        state["status"] = STEPS_PASSED
        state["reason"] = (verdict or {}).get("reason") or "بررسی ماشینی قبول شد"
        state["verdict"] = (verdict or {}).get("verdict") or "pass"
        state["gaps"] = []
        state["advisor"] = advisor_note
    else:
        gaps = []
        if not machine_ok:
            if not checks:
                gaps = ["این مرحله هیچ چک ماشینی ندارد"]
            else:
                gaps = [f"{c['name']}: {c['detail'][:160]}" for c in checks if not c["ok"]][:3]
        elif git_enabled and commit is None:
            gaps = ["ثبت گیت (commit) ناموفق بود — مرحله به‌عنوان موفق ثبت نشد"]
        elif verdict:
            gaps = list(verdict.get("gaps") or [])[:3]
        state["gaps"] = gaps
        state["verdict"] = (verdict or {}).get("verdict") or "fail"
        state["confidence"] = (verdict or {}).get("confidence")
        state["reason"] = (verdict or {}).get("reason") or "چک ماشینی رد شد"
        max_attempts = int(project.section("limits").get("max_attempts_per_step", 2))
        state["status"] = STEPS_BLOCKED if state["attempts"] >= max_attempts else STEPS_FAILED
        state["advisor"] = []

    store.save()
    if passed:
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
            f"وضعیت: {state['status']}",
        ],
    )
    store.log("loop", f"{current.id} -> {state['status']}")
    summary.update({
        "passed": passed,
        "advisor": advisor_note,
        "status": state["status"],
        "action_file": str(project.state_dir / "NEXT-ACTION.md"),
    })
    return summary


def render(summary: dict) -> str:
    if summary.get("done"):
        return "✓ همهٔ مراحل قبول شده‌اند — کاری نمانده."
    if summary.get("blocked"):
        return (
            f"⛔ مرحلهٔ {summary['step']} ({summary['title']}) متوقف است.\n"
            f"{summary.get('message', '')}\n"
            "برای ادامه: مشکل را برطرف کن و وضعیت مرحله را به pending برگردان."
        )
    if summary.get("blocked_by") == "judge_unavailable":
        return (
            f"مرحله: {summary['step']} — {summary['title']}\n"
            "چک ماشینی: ✓ قبول\n"
            "داور در دسترس نیست (اتصال اولاما) — تلاش مصرف نشد.\n"
            f"خطا: {summary.get('error', '')}"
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
