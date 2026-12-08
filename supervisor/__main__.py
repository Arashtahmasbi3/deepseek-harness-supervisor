"""CLI: python -m supervisor <command> [--project NAME]"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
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
    from .state import STEPS_BLOCKED, STEPS_FAILED, STEPS_PENDING, Store

    project = Project(args.project)
    _raw, steps = load_plan(project)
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
        step = store.data["steps"][sid]
        step["status"] = STEPS_PENDING
        step["attempts"] = 0
        step["verdict"] = None
        step["confidence"] = None
        step["reason"] = ""
        step["gaps"] = []
        step["commit"] = None
    store.data["phase"] = "running"
    store.save()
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
    supervisor = Supervisor(project)
    print(f"[supervisor] project={project.name} executor={project.section('executor').get('mode')} "
          f"judge={project.section('judge').get('model')} steps={len(supervisor.steps)}")
    supervisor.run()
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
        "executor": {"mode": mode},
        "judge": {"enabled": True, "model": "qwen3:4b"},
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


def cmd_plan(args) -> int:
    from . import planner, preflight

    project = Project(args.project)
    if not project.goal_text():
        print("goal.md خالی است؛ اول هدف را بنویس.")
        return 1
    ready, detail = preflight.check(project.section("judge"))
    if not ready:
        print(f"[plan] preflight failed: {detail}")
        print("[plan] پلن ساخته نشد؛ داور/مدل محلی آماده نیست.  ollama list را بررسی کن.")
        return 2
    print(f"[plan] project={project.name}")
    print(f"[plan] goal: {project.goal_text().splitlines()[0][:100]}")
    result = planner.build(project, rounds=args.rounds, from_raw=args.from_raw)
    plan, cov = result["plan"], result["coverage"]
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
    project = Project(args.project)
    targets = [project.workspace, project.state_dir]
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

    web_cmd = sub.add_parser("web", help="اجرای رابط هارنس در مرورگر با URL توکن‌دار")
    web_cmd.add_argument("--port", type=int, default=3080)
    web_cmd.add_argument("--no-open", action="store_true")
    web_cmd.set_defaults(func=cmd_web)

    boot_cmd = sub.add_parser("boot", help="راه‌اندازی کامل: اولاما + نگهبان‌ها + مرورگر")
    boot_cmd.add_argument("--port", type=int, default=3080)
    boot_cmd.add_argument("--no-open", action="store_true")
    boot_cmd.add_argument("--no-kill", action="store_true", help="هاست‌های دیگر DeepSeek Harness را نبند")
    boot_cmd.add_argument("--no-guard", action="store_true", help="نگهبان ری‌استارت اولاما را بالا نیاور")
    boot_cmd.add_argument("--no-watch", action="store_true", help="ناظر خودکار پروژه‌ها را بالا نیاور")
    boot_cmd.add_argument("--guard-model", default="qwen3:4b", help="مدل مورد انتظار نگهبان/داور")
    boot_cmd.set_defaults(func=cmd_boot)

    panel_cmd = sub.add_parser("panel", help="پنل زندهٔ فعالیت اولاما")
    panel_cmd.add_argument("--port", type=int, default=8771)
    panel_cmd.set_defaults(func=cmd_panel)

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
