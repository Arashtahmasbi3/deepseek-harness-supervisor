"""CLI: python -m supervisor <command> [--project NAME]"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

from . import __version__
from .executor import resolve_dsh
from .ollama import Judge
from .plan import load_plan, validate
from .settings import ROOT, Project, available_projects

PHASE_FA = {
    "idle": "آماده",
    "running": "در حال اجرا",
    "paused": "توقف موقت",
    "done": "تمام شد",
    "blocked": "نیاز به تصمیم انسان",
    "error": "خطا",
}
STATUS_FA = {
    "pending": "در انتظار",
    "running": "در حال اجرا",
    "passed": "قبول",
    "failed": "رد",
    "blocked": "متوقف",
    "unreviewed": "بدون بازبینی",
}


def _utf8() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            pass


def _ok(flag: bool) -> str:
    return "[ok]  " if flag else "[!!]  "


def cmd_doctor(args) -> int:
    problems = 0
    print(f"supervisor {__version__}  |  root: {ROOT}")

    # python
    print(f"{_ok(True)}python {sys.version.split()[0]} ({sys.executable})")

    # projects
    projects = available_projects()
    print(f"{_ok(bool(projects))}projects: {', '.join(projects) or 'none'}")

    project = None
    if args.project:
        try:
            project = Project(args.project)
            print(f"{_ok(True)}project '{project.name}' at {project.dir}")
        except SystemExit:
            print(f"{_ok(False)}project '{args.project}' not found")
            problems += 1

    # ollama
    judge_cfg = (project.section("judge") if project else None) or {
        "base_url": "http://127.0.0.1:11434",
        "model": "qwen3:4b",
    }
    judge = Judge(judge_cfg)
    ok, detail = judge.ping()
    print(f"{_ok(ok)}ollama judge: {detail}")
    problems += 0 if ok else 1
    if project and not project.section("judge").get("enabled", True):
        print("[i]   judge disabled in this project config")

    # executor
    if project:
        mode = project.section("executor").get("mode")
        print(f"[i]   executor mode: {mode}")
        if mode == "dsh":
            dsh = resolve_dsh(project.section("executor"))
            print(f"{_ok(bool(dsh))}dsh binary: {dsh or 'not found'}")
            from .settings import api_key

            key = bool(api_key())
            print(f"{_ok(key)}DEEPSEEK_API_KEY: {'found' if key else 'missing (environment or .env)'}")
            problems += 0 if (dsh and key) else 1

    # git
    git = shutil.which("git")
    print(f"{_ok(bool(git))}git: {git or 'not found'}")
    problems += 0 if git else 1

    # plan
    if project:
        try:
            _, steps = load_plan(project)
            errors = validate(project, steps)
            print(f"{_ok(not errors)}plan: {len(steps)} step(s)" + ("" if not errors else " — " + "; ".join(errors)))
            problems += 0 if not errors else 1
        except SystemExit as exc:
            print(f"{_ok(False)}{exc}")
            problems += 1

    print("")
    print("نتیجه: " + ("همه‌چیز آماده است." if problems == 0 else f"{problems} مورد نیاز به رفع دارد."))
    return 0 if problems == 0 else 1


def cmd_health(args) -> int:
    from .health import render, run

    report = run(
        model=args.model,
        use_dsh=not args.no_dsh,
        ensure=not args.no_ensure,
        timeout=args.timeout,
        panel_url=args.panel_url,
    )
    if args.json:
        print(json.dumps(report.public(), ensure_ascii=False, indent=2))
    else:
        print(render(report))
    return 0 if report.ok else 1


def cmd_validate(args) -> int:
    project = Project(args.project)
    _, steps = load_plan(project)
    errors = validate(project, steps)
    if errors:
        print("plan invalid:")
        for error in errors:
            print("  - " + error)
        return 1
    print(f"plan ok: {len(steps)} step(s), executor={project.section('executor').get('mode')}")
    for step in steps:
        print(f"  {step.id}: {step.title}  ({len(step.checks)} checks, {len(step.acceptance)} criteria)")
    from .plan import warnings

    for warning in warnings(project, steps):
        print("  [هشدار] " + warning)
    return 0


def cmd_status(args) -> int:
    from .runner import Supervisor

    supervisor = Supervisor(Project(args.project))
    snap = supervisor.snapshot()
    print(f"{snap['project']}: {PHASE_FA.get(snap['phase'], snap['phase'])}  {snap.get('message', '')}")
    print(f"elapsed={snap['elapsed_s']}s  exec={snap['stats']['executor_calls']}  judge={snap['stats']['judge_calls']}")
    for step in snap["steps"].values():
        gaps = "; ".join(step.get("gaps") or [])
        print(
            f"  {step['id']:<6} {STATUS_FA.get(step['status'], step['status']):<12} "
            f"attempts={step['attempts']} verdict={step.get('verdict') or '-'} {gaps[:90]}"
        )
    return 0


def cmd_retry(args) -> int:
    from .locks import ProjectBusy, ProjectLockManager
    from .state import STEPS_BLOCKED, STEPS_FAILED, STEPS_PENDING, Store

    project = Project(args.project)
    _raw, steps = load_plan(project)
    manager = ProjectLockManager(root=getattr(project, "root", None))
    try:
        handle = manager.acquire(project, mode="retry")
    except ProjectBusy as exc:
        print(f"project is busy; retry refused:\n  {exc}")
        return 3
    try:
        store = Store(project.state_dir, project.name, project.goal_text(), steps)
        if args.step:
            if args.step not in store.data["steps"]:
                print(f"unknown step: {args.step}")
                return 1
            targets = [args.step]
        else:
            targets = [
                sid
                for sid, s in store.data["steps"].items()
                if s.get("status") in (STEPS_BLOCKED, STEPS_FAILED)
            ]
        for sid in targets:
            store.transition(
                sid,
                STEPS_PENDING,
                attempts=0,
                producer_attempts=0,
                review_attempts=0,
                verdict=None,
                confidence=None,
                reason="",
                gaps=[],
                commit=None,
                last_attempt=None,
                attempts_history=[],
                review_pending=False,
                blocked_reason="",
                finished_at=None,
                started_at=None,
            )
        store.data["phase"] = "running"
        store.data["message"] = ""
        store.save()
    finally:
        handle.release()
    print("بازگشایی شد: " + (", ".join(targets) if targets else "(هیچ)"))
    print("ادامه: python -m supervisor run --project " + project.name)
    return 0


def cmd_run(args) -> int:
    from .runner import Supervisor

    project = Project(args.project)
    if not project.cfg.get("enabled", True):
        print("project disabled: " + (project.cfg.get("disabled_reason") or "enabled=false در config.json"))
        return 1
    if args.no_judge:
        project.cfg["judge"]["enabled"] = False
    from .locks import ProjectBusy

    try:
        supervisor = Supervisor(project, lock=True, mode="run")
    except ProjectBusy as exc:
        print(f"[supervisor] پروژه در حال اجرا است؛ اجرای هم‌زمان مجاز نیست:\n  {exc}")
        return 3
    print(f"[supervisor] project={project.name} executor={project.section('executor').get('mode')} "
          f"judge={project.section('judge').get('model')} steps={len(supervisor.steps)}")
    ok = supervisor.run()
    if not ok:
        print(f"[supervisor] اجرا نشد: {supervisor.lock_error or 'lock unavailable'}")
        return 3
    snap = supervisor.snapshot()
    print(f"\nphase={PHASE_FA.get(snap['phase'], snap['phase'])}  {snap.get('message', '')}")
    for step in snap["steps"].values():
        print(f"  {step['id']:<6} {STATUS_FA.get(step['status'], step['status']):<12} "
              f"verdict={step.get('verdict') or '-'} commit={step.get('commit') or '-'}")
    print(f"\nreport: {project.state_dir / 'report.md'}")
    return 0 if snap["phase"] == "done" else 2


def cmd_init(args) -> int:
    name = args.project
    target = ROOT / "projects" / name
    if target.exists() and not args.force:
        print(f"already exists: {target}")
        return 1
    (target / "workspace").mkdir(parents=True, exist_ok=True)
    (target / "state").mkdir(parents=True, exist_ok=True)
    (target / "scripts").mkdir(parents=True, exist_ok=True)
    mode = args.mode
    config = {
        "goal_file": "goal.md",
        "plan_file": "plan.json",
        "workspace": "workspace",
        "state_dir": "state",
        "executor": {"mode": mode, "dsh_home": str(ROOT / "logs" / "dsh-home" / name)},
        "judge": {"enabled": True, "model": "qwen3:4b"},
        "watch": {"enabled": False, "require_ready": True},
        "quality": {"require_command_check": True, "judge_high_confidence_veto": True},
        "limits": {"max_attempts_per_step": 2, "max_total_minutes": 120},
    }
    (target / "config.json").write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    (target / "goal.md").write_text(
        "# هدف پروژه\n\n"
        "این هدف را با جزئیات بنویس: خروجی نهایی چه باید باشد، چه چیزهایی ممنوع است،\n"
        "و از کجا می‌فهمیم پروژه تمام شده است.\n",
        encoding="utf-8",
    )
    (target / "plan.json").write_text(
        json.dumps(
            {
                "steps": [
                    {
                        "id": "s1",
                        "title": "عنوان مرحله اول",
                        "instruction": "دستور دقیق و قابل اجرا برای اجراکننده (هارنس).",
                        "acceptance": ["معیار قابل اندازه‌گیری اول", "معیار قابل اندازه‌گیری دوم"],
                        "checks": [{"type": "file_exists", "path": "README.md"}],
                        "command": "",
                    }
                ]
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    (target / "state" / ".gitkeep").write_text("", encoding="utf-8")
    from . import docs as docs_mod

    project = Project(name)
    created = docs_mod.ensure_docs(project)
    print(f"created {target} (executor={mode})")
    if created:
        print("docs: " + ", ".join(created))
    print("next: edit goal.md, plan.json and master-prompt.md, then run: python -m supervisor run --project " + name)
    return 0


def cmd_docs(args) -> int:
    from . import docs as docs_mod
    from .runner import Supervisor

    project = Project(args.project)
    supervisor = Supervisor(project)
    created = docs_mod.ensure_docs(project)
    docs_mod.write_checklist(project, supervisor.steps, supervisor.store)
    counts = supervisor.store.counts()
    if not args.quiet:
        docs_mod.changelog_entry(
            project,
            "به‌روزرسانی دستی اسناد",
            [
                f"وضعیت: {PHASE_FA.get(supervisor.store.data['phase'], supervisor.store.data['phase'])}",
                f"مراحل: {counts['passed']}/{counts['total']} قبول",
            ],
        )
    print("docs ready:")
    print(f"  master prompt: {project.doc('master_prompt')}")
    print(f"  changelog:     {project.doc('changelog')}")
    print(f"  checklist:     {project.doc('checklist')}")
    if created:
        print("created: " + ", ".join(created))
    return 0


def _force_rmtree(path: Path) -> None:
    import os
    import stat

    def onerror(func, target, _exc):
        try:
            os.chmod(target, stat.S_IWRITE)
            func(target)
        except OSError:
            pass

    shutil.rmtree(path, onerror=onerror)


def cmd_intake(args) -> int:
    from . import intake

    try:
        if args.status:
            if not args.project:
                print("[intake] --status needs --project")
                return 1
            mission = intake.load(Project(args.project))
            if not mission:
                print("[intake] no mission for this project")
                return 1
            print(json.dumps(intake.summary(mission), ensure_ascii=False, indent=2))
            return 0
        if args.answer:
            if not args.project:
                print("[intake] --answer needs --project")
                return 1
            result = intake.add_answer(args.answer, args.project, use_llm=args.llm)
        else:
            text = args.text
            if not text:
                text = sys.stdin.read()
            if not (text or "").strip():
                print("[intake] یک هدف طبیعی وارد کن (--text یا stdin).")
                return 1
            result = intake.create(
                text, project=args.project, use_llm=args.llm
            )
    except ValueError as exc:
        print(f"[intake] {exc}")
        return 1
    mission = result["mission"]
    print(json.dumps(intake.summary(mission), ensure_ascii=False, indent=2))
    print(f"\n[intake] goal: {result['project'].goal_path}")
    if mission["status"] == "needs_clarification":
        print("[intake] ابهام/تناقض دارد؛ پاسخ بده و دوباره intake کن (--answer).")
    print(f"[intake] برای تأیید: python -m supervisor approve --project {mission['project']} --goal")
    return 0


def cmd_approve(args) -> int:
    from . import intake

    if not args.goal and not args.plan:
        print("[approve] یکی از --goal یا --plan را بده.")
        return 1
    try:
        if args.goal:
            mission = intake.approve_goal(args.project, version=args.version)
            print(f"[approve] goal v{mission['current_goal_version']} تأیید شد.")
        if args.plan:
            mission = intake.approve_plan(args.project, version=args.version)
            print(f"[approve] plan v{mission['current_plan_version']} تأیید شد.")
    except ValueError as exc:
        print(f"[approve] {exc}")
        return 1
    return 0


def cmd_start(args) -> int:
    """One command: goal intake -> goal approval -> draft plan -> approval gate."""
    from . import intake, planner, preflight
    from .plan import PlanInvalid

    text = args.text or sys.stdin.read()
    if not (text or "").strip():
        print("[start] یک هدف طبیعی وارد کن (--text یا stdin).")
        return 1
    try:
        created = intake.create(text, project=args.project, use_llm=args.llm)
        mission = created["mission"]
        if mission.get("status") == "needs_clarification":
            print("[start] هدف ابهام دارد؛ اول پاسخ بده:")
            print(json.dumps(intake.summary(mission), ensure_ascii=False, indent=2))
            return 2
        project = created["project"]
        intake.approve_goal(project.name)
        ready, detail = preflight.check(project.section("judge"))
        if not ready:
            print(f"[start] preflight failed: {detail}")
            return 2
        result = planner.build(project, rounds=args.rounds, from_raw=args.from_raw)
        intake.register_plan(project, result["plan"])
        print(json.dumps(intake.summary(intake.load(project) or {}), ensure_ascii=False, indent=2))
        print(f"[start] plan draft ready; approve it with:")
        print(f"  python -m supervisor approve --project {project.name} --plan")
        return 0
    except (ValueError, PlanInvalid) as exc:
        print(f"[start] {exc}")
        return 2


def cmd_plan(args) -> int:
    from . import intake, planner, preflight

    project = Project(args.project)
    if not project.goal_text():
        print("goal.md خالی است؛ اول هدف را بنویس.")
        return 1
    mission = intake.load(project)
    if mission and not mission.get("goal_approved"):
        print("[plan] Goal تأیید نشده است؛ اول Goal را تأیید کن:")
        print(f"  python -m supervisor approve --project {project.name} --goal")
        return 2
    ready, detail = preflight.check(project.section("judge"))
    if not ready:
        print(f"[plan] preflight failed: {detail}")
        print("[plan] پلن ساخته نشد؛ داور/مدل محلی آماده نیست.  ollama list را بررسی کن.")
        return 2
    print(f"[plan] project={project.name}")
    print(f"[plan] goal: {project.goal_text().splitlines()[0][:100]}")
    from .plan import PlanInvalid

    try:
        result = planner.build(project, rounds=args.rounds, from_raw=args.from_raw)
    except PlanInvalid as exc:
        print("[plan] پلن نامعتبر بود؛ فایل قبلی دست‌نخورده ماند:")
        for error in exc.errors:
            print("  - " + error)
        return 2
    plan, cov = result["plan"], result["coverage"]
    if mission:
        mission = intake.register_plan(project, plan)
        print(
            f"[plan] draft v{mission.get('current_plan_version')} ثبت شد؛ "
            f"برای اجرا تأیید لازم است: python -m supervisor approve --project {project.name} --plan"
        )
    if result.get("unreviewed"):
        print("\n⚠ هشدار: داور در دسترس نبود؛ پلن بدون بازبینی اولاما ذخیره شد (unreviewed=true).")

    print("")
    for phase in plan["phases"]:
        print(f"{phase['id']}: {phase['title']}" + (f" — {phase['outcome'][:80]}" if phase["outcome"] else ""))
        for step in phase["steps"]:
            aspects = ", ".join(step.get("aspects") or [])
            print(f"   {step['id']:<7} {step['title'][:58]:<58} [{aspects}] checks={len(step['checks'])}")

    print("\nماتریس جنبه‌ها:")
    labels = planner.ASPECTS
    for aspect, steps in cov["covered"].items():
        if steps:
            mark = f"پوشش: {', '.join(steps[:4])}"
        elif aspect in cov["waived"]:
            mark = "کنار گذاشته: " + cov["waived"][aspect][:50]
        else:
            mark = "!! بدون پوشش"
        print(f"  {'✓' if steps else ('-' if aspect in cov['waived'] else '✗')} {labels[aspect]:<18} {mark}")

    print("")
    print(f"فازها: {cov['phases']} | مراحل: {cov['steps']} | پلن: {project.plan_path}")
    problems = False
    if cov["missing"]:
        problems = True
        print("پوشش ناقص — این جنبه‌ها نه مرحله دارند نه دلیل: " + ", ".join(cov["missing"]))
    if cov["steps_without_checks"]:
        problems = True
        print("این مراحل چک ماشینی ندارند: " + ", ".join(cov["steps_without_checks"]))
    if problems:
        print("می‌توانی دستی اصلاح کنی و دوباره plan بزنی، یا با --rounds بیشتر بازتولید کنی.")
        return 2
    print("پوشش کامل است. مرحلهٔ بعد: python -m supervisor validate --project " + project.name)
    return 0


def cmd_reset(args) -> int:
    from .locks import ProjectBusy, ProjectLockManager

    project = Project(args.project)
    manager = ProjectLockManager(root=getattr(project, "root", None))
    try:
        handle = manager.acquire(project, mode="reset")
    except ProjectBusy as exc:
        print(f"project is busy; reset refused:\n  {exc}")
        return 3
    targets = [project.workspace, project.state_dir]
    try:
        for target in targets:
            try:
                target.resolve().relative_to(project.dir.resolve())
            except ValueError:
                print(f"refusing to delete outside project dir: {target}")
                return 1
        if not args.yes:
            print("این فرمان پوشهٔ کاری و وضعیت پروژه را پاک می‌کند. برای اجرا --yes اضافه کنید.")
            return 1
        for target in targets:
            if target.exists():
                _force_rmtree(target)
        project.ensure_dirs()
    finally:
        handle.release()
    print(f"reset done: {project.name}")
    return 0


def cmd_import_chat(args) -> int:
    import os as _os

    from . import importer

    project = Project(args.project)
    session_id = args.session or _os.environ.get("DSH_SESSION_ID", "")
    if not session_id:
        print("session id لازم است: --session <id> یا متغیر DSH_SESSION_ID")
        return 1
    print(f"[import] session={session_id} -> project={project.name}")
    result = importer.run(project, session_id)
    print(f"[import] messages: {result['messages']}")
    print(f"[import] history:  {result['history']}")
    print(f"[import] decode:   {result.get('decode')}")
    return 0


def cmd_sync(args) -> int:
    import os as _os
    import time as _time

    from . import sync as sync_mod

    project = Project(args.project)
    session_id = args.session or _os.environ.get("DSH_SESSION_ID", "")
    if not session_id:
        try:
            import json as _json

            meta = project.dir / "chat.json"
            session_id = _json.loads(meta.read_text(encoding="utf-8")).get("imported_session", "")
        except (OSError, ValueError):
            session_id = ""
    if not session_id:
        print("session id لازم است: --session <id> یا متغیر DSH_SESSION_ID")
        return 1
    if args.once:
        sync_mod.sync_once(project, session_id)
        return 0
    sync_mod.watch(project, session_id, interval=max(5, args.interval))
    return 0


def cmd_session(args) -> int:
    from . import session_binding

    project = Project(args.project)
    try:
        if args.session_command == "bind":
            binding = session_binding.bind(
                project,
                args.session_id,
                dsh_home=args.dsh_home or "",
                workspace=args.workspace or "",
                profile=args.profile,
            )
            print(f"[session] bound {binding['session_id']} -> {project.name} "
                  f"(observer, read-only)")
            print(f"[session] home={binding['dsh_home']}")
            print(f"[session] dir={binding['session_dir']}")
            return 0
        if args.session_command == "observe":
            if args.once:
                result = session_binding.observe_once(project)
                print(f"[observe] messages={result['messages']} "
                      f"error={result['last_error'] or '-'}")
                return 0 if not result["last_error"] else 2
            session_binding.watch(project, interval=max(2, args.interval))
            return 0
        if args.session_command == "suggest":
            suggestion = session_binding.suggest_correction(project)
            if args.json:
                print(json.dumps(suggestion, ensure_ascii=False, indent=2))
            elif suggestion.get("available"):
                print(suggestion["message"])
            else:
                print(f"[suggest] {suggestion['reason']}")
            return 0
        if args.session_command == "check":
            result = session_binding.check_bound_session(project, step_id=args.step)
            print(f"[check] session={result['session_id']} step={result['step_id']} "
                  f"workspace={result['workspace']}")
            for check in result["checks"]:
                print(f"  [{'ok' if check.get('ok') else '!!'}] {check.get('name')}: "
                      f"{check.get('detail')}")
            return 0 if not result["failed"] else 2
        current = session_binding.status(project)
    except session_binding.SessionBindingError as exc:
        session_binding.record_error(
            project, str(exc),
            expected=str(getattr(exc, "expected_workspace", "") or ""),
            actual=str(getattr(exc, "actual_workspace", "") or ""),
        )
        print(f"[session] {exc}")
        return 1
    if args.json:
        print(json.dumps(current, ensure_ascii=False, indent=2))
    else:
        print(f"project: {project.name}")
        print(f"bound:   {current['bound']}")
        print(f"mode:    {current['mode']} (read_only={current['read_only']})")
        print(f"session: {current['session_id'] or '-'}")
        print(f"home:    {current['dsh_home'] or '-'}")
        print(f"dir:     {current['session_dir'] or '-'}")
        print(f"observed:{current['observed_at'] or '-'}")
        print(f"error:   {current['last_error'] or '-'}")
    return 0 if current["bound"] else 1

def cmd_dsh_home(args) -> int:
    from . import dsh_home

    project = Project(args.project)
    try:
        if args.home_command == "provision":
            result = dsh_home.provision(
                project, source_home=args.source_home or "",
                force=args.force,
            )
        elif args.home_command == "status":
            result = dsh_home.status(project)
        elif args.home_command == "start":
            result = dsh_home.start(
                project, port=args.port, source_home=args.source_home or "",
            )
        elif args.home_command == "stop":
            result = dsh_home.stop(project)
        else:
            return 1
    except dsh_home.DshHomeError as exc:
        print(f"[dsh-home] {exc}")
        return 1
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"project:  {project.name}")
        print(f"home:     {result.get('home')}")
        print(f"workspace:{result.get('workspace')}")
        if "credentials_present" in result:
            print(f"creds:    {'present (not printed)' if result['credentials_present'] else 'absent'}")
        if result.get("started") is not None:
            print(f"started:  {result['started']} pid={result.get('pid')}")
            if result.get("url"):
                print(f"url:      {result['url']}")
        if "stopped" in result:
            print(f"stopped:  {result['stopped']}")
    return 0


def cmd_guard(args) -> int:
    from . import guard

    if args.pause or args.resume:
        guard.LOGS.mkdir(parents=True, exist_ok=True)
        if args.pause:
            guard.PAUSE.write_text("paused by operator\n", encoding="utf-8")
            print(f"[guard] paused ({guard.PAUSE})")
        else:
            try:
                guard.PAUSE.unlink()
            except FileNotFoundError:
                pass
            print(f"[guard] resumed ({guard.PAUSE} removed)")
        return 0

    model = args.model or None
    if args.once:
        ok = guard.ensure(model=model)
        print("[guard] up and ready" if ok else "[guard] NOT READY")
        return 0 if ok else 1
    guard.watch(interval=args.interval, model=model)
    return 0


def cmd_loop(args) -> int:
    from . import loop as loop_mod

    project = Project(args.project)
    summary = loop_mod.tick(project, dry=args.dry, use_judge=not args.no_judge)
    print(loop_mod.render(summary))
    if args.dry:
        return 0
    if summary.get("busy"):
        return 3
    return 0 if summary.get("done") or summary.get("passed") else 2


def cmd_watch(args) -> int:
    from .watch import watch

    return watch(
        interval=args.interval,
        once=args.once,
        project_name=args.project or "",
        settle=args.settle,
        model=args.model,
        force=args.force,
    )


def cmd_sync_all(args) -> int:
    import json as _json
    import time as _time

    from . import sync as sync_mod
    from .settings import available_projects

    def one_pass() -> int:
        total = 0
        for name in available_projects():
            project = Project(name)
            session_id = ""
            try:
                session_id = _json.loads(
                    (project.dir / "chat.json").read_text(encoding="utf-8")
                ).get("imported_session", "")
            except (OSError, ValueError):
                session_id = ""
            if not session_id:
                continue
            try:
                result = sync_mod.sync_once(project, session_id, verbose=False)
                print(f"  {name}: {result['messages']} messages")
                total += 1
            except Exception as exc:  # noqa: BLE001
                print(f"  {name}: FAILED {exc}")
        return total

    if not args.watch:
        print(f"synced {one_pass()} project(s)")
        return 0

    print(f"[sync-all] every {args.interval}s — Ctrl+C to stop")
    last: dict[str, int] = {}
    try:
        while True:
            stamp = _time.strftime("%H:%M:%S")
            total = one_pass()
            print(f"[sync-all] {stamp} — {total} project(s)")
            _time.sleep(max(5, args.interval))
    except KeyboardInterrupt:
        print("\n[sync-all] stopped")
    return 0


def cmd_boot(args) -> int:
    from .boot import boot

    return boot(
        port=args.port,
        open_browser=not args.no_open,
        kill_hosts=not args.no_kill,
        start_guard=not args.no_guard,
        start_watch=not args.no_watch,
        start_scheduler=bool(args.scheduler),
        scheduler_max_concurrency=args.scheduler_max_concurrency,
        guard_model=args.guard_model,
    )


def cmd_panel(args) -> int:
    from .ollama_panel import serve

    return serve(port=args.port)


def cmd_proxy(args) -> int:
    from .proxy import serve

    return serve(port=args.port)


def cmd_web(args) -> int:
    from .weblaunch import launch

    return launch(port=args.port, open_browser=not args.no_open)


def cmd_rebuild_usage(args) -> int:
    from .rebuild import run as rebuild_run

    report = rebuild_run(apply=args.apply, db_path=Path(args.db) if args.db else None)
    summary = report.get("summary") or {}
    print(
        f"[rebuild] applied={report.get('applied')} projects={summary.get('projects', 0)} "
        f"rebuilt={summary.get('rebuilt', 0)} unknown={summary.get('unknown', 0)} "
        f"errors={summary.get('errors', 0)}"
    )
    print(f"[rebuild] report: {report.get('md_report')}")
    if not args.apply:
        print("[rebuild] dry-run؛ برای نوشتن state ها --apply بده.")
    return 0


def cmd_scheduler(args) -> int:
    from .scheduler import TaskScheduler

    scheduler = TaskScheduler(
        max_concurrency=args.max_concurrency,
        backoff_base_s=args.backoff_base,
        backoff_max_s=args.backoff_max,
        stuck_after_s=args.stuck_after,
    )
    if args.pause:
        scheduler.pause()
        print("[scheduler] paused")
        return 0
    if args.resume:
        scheduler.resume()
        print("[scheduler] resumed")
        return 0
    if args.cancel:
        ok = scheduler.cancel(args.cancel)
        print(f"[scheduler] cancel {args.cancel}: {'ok' if ok else 'not cancellable'}")
        return 0 if ok else 1
    if args.enqueue:
        try:
            task = scheduler.enqueue(
                args.enqueue,
                priority=args.priority,
                depends_on=args.depends_on or [],
                max_attempts=args.max_attempts,
                mode=args.mode,
                force=args.force,
            )
        except ValueError as exc:
            print(f"[scheduler] enqueue failed: {exc}")
            return 1
        if task.get("existing") or task.get("already_completed"):
            print(f"[scheduler] task already exists: {task.get('id')} status={task.get('status')}")
        else:
            print(f"[scheduler] enqueued {task['id']} project={task['project']} priority={task['priority']}")
    if args.status or not args.once and not args.watch:
        print(json.dumps(scheduler.status(), ensure_ascii=False, indent=2))
        return 0
    if args.once:
        scheduler.drain(timeout=args.timeout)
        print(json.dumps(scheduler.status(), ensure_ascii=False, indent=2))
        return 0
    if args.watch:
        print(f"[scheduler] watching queue every {args.interval}s (Ctrl+C to stop)")
        try:
            while True:
                scheduler.tick()
                time.sleep(max(1, args.interval))
        except KeyboardInterrupt:
            print("\n[scheduler] stopped")
        return 0
    return 0


def cmd_correct(args) -> int:
    from . import intake
    from .correction import ClosedLoopCorrector
    from .plan import load_plan
    from .state import Store

    project = Project(args.project)
    block = intake.gate(project)
    if block:
        print(f"[correct] {block}")
        return 2
    _meta, steps = load_plan(project)
    by_id = {step.id: step for step in steps}
    store = Store(project.state_dir, project.name, project.goal_text(), steps)
    step = by_id.get(args.step) if args.step else next(
        (item for item in steps if store.step(item.id)["status"] in {"failed", "blocked"}),
        steps[0] if steps else None,
    )
    if step is None:
        print("[correct] step not found")
        return 1
    corrector = ClosedLoopCorrector(
        project, step,
        max_attempts=args.max_attempts,
        timeout=args.timeout,
        producer=args.producer,
        session_id=args.session,
        force=True,
    )
    result = corrector.run()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("accepted") else 2


def cmd_issues(args) -> int:
    from .issues import IssueStore

    store = IssueStore(Project(args.project))
    print(json.dumps(store.all(args.status), ensure_ascii=False, indent=2))
    return 0


def cmd_revisions(args) -> int:
    from .revision import RevisionStore

    store = RevisionStore(Project(args.project))
    items = store.for_step(args.step) if args.step else store.all()
    print(json.dumps(items, ensure_ascii=False, indent=2))
    return 0


def cmd_test(args) -> int:
    from .plan import load_plan
    from .test_orchestrator import TestOrchestrator

    project = Project(args.project)
    _meta, steps = load_plan(project)
    by_id = {step.id: step for step in steps}
    step = by_id.get(args.step) if args.step else (steps[0] if steps else None)
    files = [item.strip() for item in args.files.split(",") if item.strip()]
    report = TestOrchestrator(project, step).run(
        files=files or None, regression=not args.no_regression
    )
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"[test] run={report['run_id']} profile={report.get('profile')} ok={report['ok']}")
        for result in report["results"]:
            print(f"  {result.get('suite'):<12} {result.get('status'):<10} "
                  f"{str(result.get('reason') or '')[:80]}")
        print(f"[test] report: {report['report_md']}")
    return 0 if report.get("ok") else 2


def cmd_mark_ready(args) -> int:
    project = Project(args.project)
    project.state_dir.mkdir(parents=True, exist_ok=True)
    (project.state_dir / "READY-FOR-REVIEW").write_text("ready\n", encoding="utf-8")
    path = project.state_dir / "state.json"
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    if isinstance(state, dict):
        state["ready_for_review"] = True
        state["phase"] = "ready_for_review"
        path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[ready] {project.name}: READY-FOR-REVIEW created")
    return 0


def cmd_release(args) -> int:
    from .release import ReleaseError, ReleaseManager

    project = Project(args.project)
    manager = ReleaseManager(project)
    try:
        if args.prepare:
            record = manager.prepare(args.task or "task", args.revision or "rev")
            print(json.dumps(record, ensure_ascii=False, indent=2))
            return 0
        if args.approve_hash:
            result = manager.publish_check(
                args.approve_hash, approved=True, approved_commit=args.approve_hash
            )
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        if args.commit:
            if not args.step:
                print("[release] --commit requires --step and passing tests")
                return 2
            from .plan import load_plan
            _meta, steps = load_plan(project)
            step = next((item for item in steps if item.id == args.step), None)
            if step is None:
                print(f"[release] unknown step: {args.step}")
                return 2
            quality = manager.quality_gate(step)
            result = manager.commit(args.commit, args.task or "task",
                                    args.revision or "rev", quality=quality)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        if args.rollback:
            result = manager.rollback(args.rollback, approved=bool(args.approve))
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        print(json.dumps(manager.status(), ensure_ascii=False, indent=2))
        return 0
    except ReleaseError as exc:
        print(f"[release] {exc}")
        return 2


def cmd_performance(args) -> int:
    from .multiagent import PerformanceStore

    store = PerformanceStore()
    report = store.report(args.days)
    if args.rank:
        print(json.dumps(store.ranking(args.task_type), ensure_ascii=False, indent=2))
    else:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.write and args.project:
        project = Project(args.project)
        path = project.state_dir / f"performance-{args.days}d.md"
        path.write_text("# Performance report\n\n```json\n" +
                        json.dumps(report, ensure_ascii=False, indent=2) +
                        "\n```\n", encoding="utf-8")
        print(f"[performance] {path}")
    return 0


def cmd_budget(args) -> int:
    from .multiagent import BudgetManager

    print(json.dumps(BudgetManager(Project(args.project)).status(),
                     ensure_ascii=False, indent=2))
    return 0


def cmd_prompts(args) -> int:
    from .prompts import PromptRegistry

    project = Project(args.project)
    registry = PromptRegistry(project)
    if args.optimize and args.name:
        failures = [item.strip() for item in args.optimize.split(",") if item.strip()]
        print(json.dumps(registry.optimize(args.name, failures),
                         ensure_ascii=False, indent=2))
        return 0
    if args.activate and args.name:
        try:
            record = registry.activate(args.name, args.activate, approved=bool(args.approve))
        except (PermissionError, KeyError) as exc:
            print(f"[prompts] {exc}")
            return 2
        print(json.dumps(record, ensure_ascii=False, indent=2))
        return 0
    print(json.dumps(registry.report(), ensure_ascii=False, indent=2))
    return 0


def cmd_team(args) -> int:
    from .multiagent import ReviewBoard
    from .plan import load_plan
    from .state import Store

    project = Project(args.project)
    _meta, steps = load_plan(project)
    step = next((item for item in steps if item.id == args.step), steps[0] if steps else None)
    if step is None:
        print("[team] no step")
        return 1
    store = Store(project.state_dir, project.name, project.goal_text(), steps)
    state = store.step(step.id)
    evidence = {
        "checks": state.get("checks") or [],
        "files": (state.get("last_attempt") or {}).get("files") or [],
        "diff": (state.get("last_attempt") or {}).get("diff") or "",
        "outside_scope": [],
        "tests": (state.get("last_attempt") or {}).get("tests"),
    }
    board = ReviewBoard.from_config(project)
    print(json.dumps(board.review(project, step, None, evidence, []),
                     ensure_ascii=False, indent=2))
    return 0


def cmd_agent(args) -> int:
    import uuid
    from .agent_comm import AgentCommunicationLayer
    from .settings import Project
    from . import intake

    project = Project(args.project) if args.project else None
    workspace = Path(project.workspace) if project else Path.cwd()
    mission = intake.load(project) if project else None
    mission_id = args.mission_id or (mission or {}).get("id") or (
        f"mission-{project.name}" if project else "mission-cli"
    )
    task_id = args.task_id or "task-" + uuid.uuid4().hex[:10]
    layer = AgentCommunicationLayer()
    if args.capabilities:
        print(json.dumps(layer.capabilities(), ensure_ascii=False, indent=2))
        return 0
    if args.select:
        print(json.dumps(layer.select(task_type=args.task_type,
                                      requires=[x for x in args.requires.split(",") if x],
                                      preferred=args.producer), ensure_ascii=False, indent=2))
        return 0
    if args.history:
        print(json.dumps(layer.history(args.session, limit=args.limit), ensure_ascii=False, indent=2))
        return 0
    if args.dlq:
        print(json.dumps(layer.dead_letters(), ensure_ascii=False, indent=2))
        return 0
    if args.retry:
        print(json.dumps(layer.retry(args.retry), ensure_ascii=False, indent=2))
        return 0
    if args.status:
        if args.session:
            print(json.dumps(layer.status(args.session), ensure_ascii=False, indent=2))
        else:
            print(json.dumps(layer.sessions.list(), ensure_ascii=False, indent=2))
        return 0
    if args.cancel:
        ok = layer.cancel(args.session or args.cancel)
        print(f"[agent] cancel: {'ok' if ok else 'not cancellable'}")
        return 0 if ok else 1
    if args.recover:
        print(json.dumps(layer.recover(args.session or args.recover), ensure_ascii=False, indent=2))
        return 0
    if args.close:
        layer.close(args.session or args.close)
        print("[agent] closed")
        return 0
    config = dict(project.section("executor")) if project else {}
    if args.dispatch:
        result = layer.dispatch(
            mission_id, task_id, args.dispatch, workspace=workspace,
            producer=args.producer, requires=[x for x in args.requires.split(",") if x],
            timeout=args.timeout, config=config, task_type=args.task_type,
        )
    elif args.message:
        if not args.session:
            print("[agent] --message needs --session")
            return 1
        result = layer.send_message(args.session, args.message, timeout=args.timeout,
                                    task_id=task_id)
    else:
        print("[agent] one of --dispatch/--message/--status/--history/--cancel/--recover/--capabilities is required")
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if not args.keep and result.get("session_id"):
        layer.close(result["session_id"])
    return 0 if result.get("ok") else 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="supervisor", description="ناظر پروژه: هارنس را مرحله‌به‌مرحله کنترل می‌کند")
    parser.add_argument("--version", action="version", version=f"supervisor {__version__}")
    sub = parser.add_subparsers(dest="cmd", required=True)

    doctor = sub.add_parser("doctor", help="بررسی آمادگی سیستم")
    doctor.add_argument("--project", default=None)
    doctor.set_defaults(func=cmd_doctor)

    health = sub.add_parser("health", help="تست سرتاسری DSH → ناظر → Ollama")
    health.add_argument("--model", default="qwen3:4b")
    health.add_argument("--no-dsh", action="store_true", help="فقط اولاما/داور را تست کن، DSH را نه")
    health.add_argument("--no-ensure", action="store_true", help="اولاما را خودکار بالا نیاور")
    health.add_argument("--timeout", type=float, default=180.0)
    health.add_argument("--panel-url", default="http://127.0.0.1:8771")
    health.add_argument("--json", action="store_true")
    health.set_defaults(func=cmd_health)

    validate = sub.add_parser("validate", help="بررسی plan.json")
    validate.add_argument("--project", required=True)
    validate.set_defaults(func=cmd_validate)

    status = sub.add_parser("status", help="وضعیت فعلی پروژه")
    status.add_argument("--project", required=True)
    status.set_defaults(func=cmd_status)

    run = sub.add_parser("run", help="اجرای حلقه بدون داشبورد")
    run.add_argument("--project", required=True)
    run.add_argument("--no-judge", action="store_true")
    run.set_defaults(func=cmd_run)

    retry = sub.add_parser("retry", help="بازگشایی مرحلهٔ متوقف/رد برای تلاش دوباره")
    retry.add_argument("--project", required=True)
    retry.add_argument("--step", default="", help="فقط یک مرحله؛ بدون آن همهٔ مراحل متوقف")
    retry.set_defaults(func=cmd_retry)

    init = sub.add_parser("init", help="ساخت اسکلت پروژه جدید")
    init.add_argument("--project", required=True)
    init.add_argument("--mode", choices=["dsh", "script"], default="dsh")
    init.add_argument("--force", action="store_true")
    init.set_defaults(func=cmd_init)

    reset = sub.add_parser("reset", help="پاک کردن پوشهٔ کاری و وضعیت پروژه")
    reset.add_argument("--project", required=True)
    reset.add_argument("--yes", action="store_true")
    reset.set_defaults(func=cmd_reset)

    docs = sub.add_parser("docs", help="ساخت/به‌روزرسانی مستر پرامپت، تاریخچه و چک‌لیست")
    docs.add_argument("--project", required=True)
    docs.add_argument("--quiet", action="store_true")
    docs.set_defaults(func=cmd_docs)

    plan_cmd = sub.add_parser("plan", help="شکستن هدف به فاز/مرحله/چک + بازرسی داور")
    plan_cmd.add_argument("--project", required=True)
    plan_cmd.add_argument("--rounds", type=int, default=2)
    plan_cmd.add_argument("--from-raw", action="store_true", help="استفاده از آخرین خروجی ذخیره‌شدهٔ پلن‌ساز")
    plan_cmd.set_defaults(func=cmd_plan)

    intake_cmd = sub.add_parser("intake", help="دریافت هدف طبیعی، ساخت Goal و سؤال‌های تکمیلی")
    intake_cmd.add_argument("--text", default="", help="متن خام هدف؛ اگر خالی باشد از stdin خوانده می‌شود")
    intake_cmd.add_argument("--project", default="", help="پروژهٔ موجود/جدید؛ خالی = ساخت خودکار")
    intake_cmd.add_argument("--answer", default="", help="پاسخ تکمیلی به سؤال‌ها")
    intake_cmd.add_argument("--status", action="store_true", help="نمایش mission پروژه")
    intake_cmd.add_argument("--llm", action="store_true", help="استفاده از DeepSeek برای استخراج (اختیاری)")
    intake_cmd.set_defaults(func=cmd_intake)

    start_cmd = sub.add_parser("start", help="یک فرمان: هدف → Goal تأییدشده → پیش‌نویس Plan")
    start_cmd.add_argument("--text", default="", help="متن خام هدف؛ اگر خالی باشد از stdin خوانده می‌شود")
    start_cmd.add_argument("--project", default="", help="پروژهٔ موجود/جدید")
    start_cmd.add_argument("--llm", action="store_true", help="استفاده از DeepSeek برای استخراج")
    start_cmd.add_argument("--rounds", type=int, default=2)
    start_cmd.add_argument("--from-raw", action="store_true")
    start_cmd.set_defaults(func=cmd_start)

    approve_cmd = sub.add_parser("approve", help="تأیید صریح Goal یا Plan (دروازهٔ اجرا)")
    approve_cmd.add_argument("--project", required=True)
    approve_cmd.add_argument("--goal", action="store_true")
    approve_cmd.add_argument("--plan", action="store_true")
    approve_cmd.add_argument("--version", type=int, default=0)
    approve_cmd.set_defaults(func=cmd_approve)

    ready_cmd = sub.add_parser("mark-ready", help="اعلام صریح آمادهٔ بررسی برای watch")
    ready_cmd.add_argument("--project", required=True)
    ready_cmd.set_defaults(func=cmd_mark_ready)

    imp = sub.add_parser("import-chat", help="انتقال تاریخچهٔ سشن دسکتاپ به یک چت")
    imp.add_argument("--project", required=True)
    imp.add_argument("--session", default="")
    imp.set_defaults(func=cmd_import_chat)

    sync_cmd = sub.add_parser("sync", help="همگام‌سازی زندهٔ سشن دسکتاپ با چت اپ")
    sync_cmd.add_argument("--project", required=True)
    sync_cmd.add_argument("--session", default="")
    sync_cmd.add_argument("--interval", type=int, default=20)
    sync_cmd.add_argument("--once", action="store_true")
    sync_cmd.set_defaults(func=cmd_sync)

    session_cmd = sub.add_parser(
        "session", help="Ø§ØªØµØ§Ù„ read-only Ù¾Ø±ÙˆÚ˜Ù‡ Ø¨Ù‡ Session Ø±Ø§Ø¨Ø· DSH (observer)"
    )
    session_sub = session_cmd.add_subparsers(dest="session_command", required=True)
    session_bind = session_sub.add_parser("bind", help="bind ØµØ±ÛŒØ Ø¨Ù‡ Session Ù…ÙˆØ¬ÙˆØ¯")
    session_bind.add_argument("--project", required=True)
    session_bind.add_argument("--session-id", required=True)
    session_bind.add_argument("--dsh-home", default="")
    session_bind.add_argument("--workspace", default="")
    session_bind.add_argument("--profile", default="web")
    session_bind.set_defaults(func=cmd_session)
    session_observe = session_sub.add_parser(
        "observe", help="Ø®ÙˆØ§Ù†Ø¯Ù† Ø²Ù†Ø¯Ù‡Ù” transcript Ø¨Ø¯ÙˆÙ† Ù†ÙˆØ´ØªÙ† Ø¯Ø± Session"
    )
    session_observe.add_argument("--project", required=True)
    session_observe.add_argument("--once", action="store_true")
    session_observe.add_argument("--interval", type=int, default=20)
    session_observe.set_defaults(func=cmd_session)
    session_status = session_sub.add_parser("status", help="ÙˆØ¶Ø¹ÛŒØª binding/observer")
    session_status.add_argument("--project", required=True)
    session_status.add_argument("--json", action="store_true")
    session_status.set_defaults(func=cmd_session)
    session_suggest = session_sub.add_parser(
        "suggest", help="Ø³Ø§Ø®Øª Ù¾ÛŒØ´Ù†Ù‡Ø§Ø¯ correction Ø¨Ø±Ø§ÛŒ Ø§Ø±Ø³Ø§Ù„ Ø¯Ø³ØªÛŒ Ø¯Ø± DSH"
    )
    session_suggest.add_argument("--project", required=True)
    session_suggest.add_argument("--json", action="store_true")
    session_suggest.set_defaults(func=cmd_session)
    session_check = session_sub.add_parser(
        "check", help="Ø§Ø¬Ø±Ø§ÛŒ checkÙ‡Ø§ÛŒ Ù…Ø³ØªÙ‚Ù„ Ø±ÙˆÛŒ workspace Ù…ØªØµÙ„ Ø¨Ù‡ Session (read-only)"
    )
    session_check.add_argument("--project", required=True)
    session_check.add_argument("--step", default="")
    session_check.set_defaults(func=cmd_session)

    dsh_home_cmd = sub.add_parser(
        "dsh-home", help="Home ایزولهٔ هر پروژه برای DSH UI و مدیریت process آن"
    )
    dsh_sub = dsh_home_cmd.add_subparsers(dest="home_command", required=True)
    dsh_provision = dsh_sub.add_parser("provision")
    dsh_provision.add_argument("--project", required=True)
    dsh_provision.add_argument("--source-home", default="")
    dsh_provision.add_argument("--force", action="store_true")
    dsh_provision.add_argument("--json", action="store_true")
    dsh_provision.set_defaults(func=cmd_dsh_home)
    dsh_status = dsh_sub.add_parser("status")
    dsh_status.add_argument("--project", required=True)
    dsh_status.add_argument("--json", action="store_true")
    dsh_status.set_defaults(func=cmd_dsh_home)
    dsh_start = dsh_sub.add_parser("start")
    dsh_start.add_argument("--project", required=True)
    dsh_start.add_argument("--port", type=int, default=8795)
    dsh_start.add_argument("--source-home", default="")
    dsh_start.add_argument("--json", action="store_true")
    dsh_start.set_defaults(func=cmd_dsh_home)
    dsh_stop = dsh_sub.add_parser("stop")
    dsh_stop.add_argument("--project", required=True)
    dsh_stop.add_argument("--json", action="store_true")
    dsh_stop.set_defaults(func=cmd_dsh_home)

    web_cmd = sub.add_parser("web", help="اجرای رابط هارنس در مرورگر با URL توکن‌دار")
    web_cmd.add_argument("--port", type=int, default=3080)
    web_cmd.add_argument("--no-open", action="store_true")
    web_cmd.set_defaults(func=cmd_web)

    boot_cmd = sub.add_parser("boot", help="راه‌اندازی کامل: اولاما + نگهبان‌ها + مرورگر")
    boot_cmd.add_argument("--port", type=int, default=3080)
    boot_cmd.add_argument("--no-open", action="store_true")
    boot_cmd.add_argument("--no-kill", action="store_true", help="سازگاری قدیمی؛ در هر حالت میزبان‌های خارجی کشته نمی‌شوند")
    boot_cmd.add_argument("--no-guard", action="store_true", help="نگهبان ری‌استارت اولاما را بالا نیاور")
    boot_cmd.add_argument("--no-watch", action="store_true", help="ناظر خودکار پروژه‌ها را بالا نیاور")
    boot_cmd.add_argument("--scheduler", action="store_true", help="زمان‌بند اجرای خودکار صف را (opt-in) بالا بیاور")
    boot_cmd.add_argument("--scheduler-max-concurrency", type=int, default=1)
    boot_cmd.add_argument("--guard-model", default="qwen3:4b", help="مدل مورد انتظار نگهبان/داور")
    boot_cmd.set_defaults(func=cmd_boot)

    panel_cmd = sub.add_parser("panel", help="پنل زندهٔ فعالیت اولاما")
    panel_cmd.add_argument("--port", type=int, default=8771)
    panel_cmd.set_defaults(func=cmd_panel)

    rebuild_cmd = sub.add_parser(
        "rebuild-usage", help="بازسازی آمار توکن پروژه‌ها از Sessionهای DSH + migration تاریخچه"
    )
    rebuild_cmd.add_argument("--apply", action="store_true", help="نوشتن stats اصلاح‌شده در state.json")
    rebuild_cmd.add_argument("--db", default="", help="مسیر telemetry.sqlite (پیش‌فرض logs/)")
    rebuild_cmd.set_defaults(func=cmd_rebuild_usage)

    sched_cmd = sub.add_parser("scheduler", help="صف و زمان‌بند اجرای پروژه‌ها")
    sched_cmd.add_argument("--enqueue", default="", help="نام پروژه برای افزودن به صف")
    sched_cmd.add_argument("--priority", type=int, default=0)
    sched_cmd.add_argument("--depends-on", action="append", default=[], help="task id پیش‌نیاز (تکرارپذیر)")
    sched_cmd.add_argument("--mode", default="run", choices=["run"])
    sched_cmd.add_argument("--max-attempts", type=int, default=2)
    sched_cmd.add_argument("--force", action="store_true", help="نادیده‌گرفتن dedupe برای task تکمیل‌شده")
    sched_cmd.add_argument("--pause", action="store_true")
    sched_cmd.add_argument("--resume", action="store_true")
    sched_cmd.add_argument("--cancel", default="")
    sched_cmd.add_argument("--status", action="store_true")
    sched_cmd.add_argument("--once", action="store_true", help="اجرای صف تا خالی‌شدن ظرفیت فعلی")
    sched_cmd.add_argument("--watch", action="store_true", help="حلقهٔ دائمی tick")
    sched_cmd.add_argument("--interval", type=int, default=5)
    sched_cmd.add_argument("--max-concurrency", type=int, default=1)
    sched_cmd.add_argument("--backoff-base", type=float, default=5.0)
    sched_cmd.add_argument("--backoff-max", type=float, default=300.0)
    sched_cmd.add_argument("--stuck-after", type=float, default=180.0)
    sched_cmd.add_argument("--timeout", type=float, default=300.0)
    sched_cmd.set_defaults(func=cmd_scheduler)

    agent_cmd = sub.add_parser("agent", help="ارتباط دوطرفه با Producer (DSH SDK / headless)")
    agent_cmd.add_argument("--project", default="", help="پروژه برای workspace/mission/config")
    agent_cmd.add_argument("--dispatch", default="", help="متن Task برای ارسال به Producer")
    agent_cmd.add_argument("--message", default="", help="پیام جدید به Session فعال")
    agent_cmd.add_argument("--session", default="", help="Session id")
    agent_cmd.add_argument("--task-id", default="")
    agent_cmd.add_argument("--mission-id", default="")
    agent_cmd.add_argument("--producer", default="", help="dsh / headless / adapter name")
    agent_cmd.add_argument("--requires", default="streaming,events")
    agent_cmd.add_argument("--task-type", default="code", choices=["code", "long_running", "interactive", "self_correcting", "one_shot"])
    agent_cmd.add_argument("--timeout", type=float, default=300.0)
    agent_cmd.add_argument("--status", action="store_true")
    agent_cmd.add_argument("--history", action="store_true")
    agent_cmd.add_argument("--dlq", action="store_true", help="نمایش Dead Letter Queue")
    agent_cmd.add_argument("--retry", default="", help="message_id برای retry")
    agent_cmd.add_argument("--cancel", nargs="?", const="", default="")
    agent_cmd.add_argument("--recover", nargs="?", const="", default="")
    agent_cmd.add_argument("--close", nargs="?", const="", default="")
    agent_cmd.add_argument("--capabilities", action="store_true")
    agent_cmd.add_argument("--select", action="store_true")
    agent_cmd.add_argument("--keep", action="store_true", help="Session/process را بعد از دستور باز نگه دار")
    agent_cmd.add_argument("--limit", type=int, default=200)
    agent_cmd.set_defaults(func=cmd_agent)

    correct_cmd = sub.add_parser("correct", help="چرخهٔ خودکار اصلاح: Issue → Revision → Producer → Verify")
    correct_cmd.add_argument("--project", required=True)
    correct_cmd.add_argument("--step", default="")
    correct_cmd.add_argument("--max-attempts", type=int, default=3)
    correct_cmd.add_argument("--timeout", type=float, default=300.0)
    correct_cmd.add_argument("--producer", default="")
    correct_cmd.add_argument("--session", default="")
    correct_cmd.set_defaults(func=cmd_correct)

    issues_cmd = sub.add_parser("issues", help="نمایش Issueهای پروژه")
    issues_cmd.add_argument("--project", required=True)
    issues_cmd.add_argument("--status", default="")
    issues_cmd.set_defaults(func=cmd_issues)

    revisions_cmd = sub.add_parser("revisions", help="نمایش Revision Requestهای پروژه")
    revisions_cmd.add_argument("--project", required=True)
    revisions_cmd.add_argument("--step", default="")
    revisions_cmd.set_defaults(func=cmd_revisions)

    test_cmd = sub.add_parser("test", help="TestOrchestrator: انتخاب و اجرای تست‌های مرتبط + گزارش")
    test_cmd.add_argument("--project", required=True)
    test_cmd.add_argument("--step", default="")
    test_cmd.add_argument("--files", default="", help="فایل‌های تغییرکرده (comma-separated)")
    test_cmd.add_argument("--no-regression", action="store_true")
    test_cmd.add_argument("--json", action="store_true")
    test_cmd.set_defaults(func=cmd_test)

    release_cmd = sub.add_parser("release", help="Branch/Commit/Rollback با Quality Gate و بدون Push خودکار")
    release_cmd.add_argument("--project", required=True)
    release_cmd.add_argument("--prepare", action="store_true")
    release_cmd.add_argument("--commit", default="")
    release_cmd.add_argument("--step", default="")
    release_cmd.add_argument("--approve-hash", default="")
    release_cmd.add_argument("--task", default="")
    release_cmd.add_argument("--revision", default="")
    release_cmd.add_argument("--rollback", default="")
    release_cmd.add_argument("--approve", action="store_true", help="تأیید صریح rollback")
    release_cmd.set_defaults(func=cmd_release)

    perf_cmd = sub.add_parser("performance", help="گزارش عملکرد Agentها")
    perf_cmd.add_argument("--project", default="")
    perf_cmd.add_argument("--days", type=int, default=30)
    perf_cmd.add_argument("--task-type", default="")
    perf_cmd.add_argument("--rank", action="store_true")
    perf_cmd.add_argument("--write", action="store_true")
    perf_cmd.set_defaults(func=cmd_performance)

    budget_cmd = sub.add_parser("budget", help="وضعیت بودجهٔ توکن/هزینه")
    budget_cmd.add_argument("--project", required=True)
    budget_cmd.set_defaults(func=cmd_budget)

    prompts_cmd = sub.add_parser("prompts", help="نسخه‌ها/ارزیابی/بهبود Promptها")
    prompts_cmd.add_argument("--project", required=True)
    prompts_cmd.add_argument("--name", default="planner")
    prompts_cmd.add_argument("--optimize", default="")
    prompts_cmd.add_argument("--activate", default="")
    prompts_cmd.add_argument("--approve", action="store_true")
    prompts_cmd.set_defaults(func=cmd_prompts)

    team_cmd = sub.add_parser("team", help="اجرای ReviewBoard تخصصی روی شواهد مرحله")
    team_cmd.add_argument("--project", required=True)
    team_cmd.add_argument("--step", default="")
    team_cmd.set_defaults(func=cmd_team)

    proxy_cmd = sub.add_parser("proxy", help="proxy توکن‌شمار برای همهٔ کلاینت‌های اولاما")
    proxy_cmd.add_argument("--port", type=int, default=11435)
    proxy_cmd.set_defaults(func=cmd_proxy)

    loop_cmd = sub.add_parser("loop", help="یک دور f: بررسی، تصمیم، نوشتن دستور بعدی")
    loop_cmd.add_argument("--project", required=True)
    loop_cmd.add_argument("--dry", action="store_true")
    loop_cmd.add_argument("--no-judge", action="store_true")
    loop_cmd.set_defaults(func=cmd_loop)

    watch_cmd = sub.add_parser("watch", help="ناظر خودکار: tick پروژه‌های دارای مرحلهٔ باز")
    watch_cmd.add_argument("--project", default="")
    watch_cmd.add_argument("--interval", type=float, default=15.0)
    watch_cmd.add_argument("--settle", type=float, default=8.0)
    watch_cmd.add_argument("--model", default="")
    watch_cmd.add_argument("--once", action="store_true")
    watch_cmd.add_argument("--force", action="store_true", help="بدون انتظار settle و بدون چک داور")
    watch_cmd.set_defaults(func=cmd_watch)

    guard_cmd = sub.add_parser("guard", help="زنده نگه داشتن اولاما (ری‌استارت خودکار)")
    guard_cmd.add_argument("--once", action="store_true")
    guard_cmd.add_argument("--interval", type=int, default=60)
    guard_cmd.add_argument("--model", default="", help="مدل مورد انتظار داور (مثلاً qwen3:4b)")
    guard_cmd.add_argument("--pause", action="store_true", help="توقف موقت ری‌استارت خودکار")
    guard_cmd.add_argument("--resume", action="store_true", help="فعال‌کردن دوبارهٔ ری‌استارت خودکار")
    guard_cmd.set_defaults(func=cmd_guard)

    sync_all = sub.add_parser("sync-all", help="همگام‌سازی همهٔ چت‌های دارای سشن")
    sync_all.add_argument("--watch", action="store_true")
    sync_all.add_argument("--interval", type=int, default=15)
    sync_all.set_defaults(func=cmd_sync_all)
    return parser


def main(argv=None) -> int:
    _utf8()
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
