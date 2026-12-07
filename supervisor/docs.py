"""Per-project documents that live next to the plan and grow with the run:

  master-prompt.md  - standing rules every step must follow (human written, AI read)
  CHANGELOG.md      - what changed, commit by commit, attempt by attempt
  CHECKLIST.md      - auto-built checklist, refreshed after every attempt
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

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

MASTER_TEMPLATE = """# مستر پرامپت پروژه

> این فایل قوانین ثابت پروژه است. هر مرحله، قبل از اجرا، عیناً به اجراکننده (هارنس)
> داده می‌شود و خلاصه‌اش به داور هم نشان داده می‌شود. هر وقت خواستی رفتار کل پروژه را
> عوض کنی، همین‌جا بنویس؛ لازم نیست پلن را دست بزنی.

## هدف در یک خط
(این پروژه چه چیزی را باید تحویل بدهد؟)

## قوانین سخت
- فقط داخل پوشهٔ کاری کار کن؛ هیچ فایلی بیرون آن را تغییر نده.
- کتابخانهٔ بیرونی اضافه نکن مگر صریحاً خواسته شده باشد.
- هر تغییری که می‌دهی باید با یک دستور قابل اجرا تأیید شود (تست، اجرا، یا بررسی فایل).
- چیزی را «بعداً انجام می‌دهم» ننویس؛ یا انجام بده یا صریح بگو نشد.

## سبک
- کد خوانا با نام‌های روشن؛ توضیح کوتاه بالای هر تابع.
- پیام‌های خطا و مستندات فارسی، نام‌های کد انگلیسی.

## ممنوع
- حذف یا بازنویسی فایل‌های موجود بدون دلیل در دستور همان مرحله.
- تغییر تنظیمات محیطی ماشین (متغیرهای سیستم، رجیستری، سرویس‌ها).
"""

CHANGELOG_TEMPLATE = """# تاریخچهٔ تغییرات و اصلاحات

> این فایل را خودِ ناظر می‌نویسد: هر تلاش، هر حکم داور، هر کامیت.
> دستی ویرایشش نکن؛ فقط بخوان.

"""

CHECKLIST_TEMPLATE = """# چک‌لیست پروژه

> این فایل بعد از هر تلاش از نو ساخته می‌شود: از پلن، وضعیت مراحل، نتیجهٔ بررسی‌های
> ماشینی، ایرادهای داور و مواردی که خودِ هوش مصنوعی در اجرا کشف کرده است.
"""

TEMPLATES = {
    "master_prompt": MASTER_TEMPLATE,
    "changelog": CHANGELOG_TEMPLATE,
    "checklist": CHECKLIST_TEMPLATE,
}


def _stamp() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def ensure_docs(project, force: bool = False) -> list[str]:
    created: list[str] = []
    for key, template in TEMPLATES.items():
        path: Path = project.doc(key)
        if force or not path.is_file():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(template, encoding="utf-8")
            created.append(path.name)
    return created


def master_prompt(project) -> str:
    try:
        return project.doc("master_prompt").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def changelog_entry(project, heading: str, bullets: list[str]) -> None:
    path: Path = project.doc("changelog")
    if not path.is_file():
        ensure_docs(project)
    block = [f"## {_stamp()} — {heading}", ""]
    block.extend(f"- {bullet}" for bullet in bullets)
    block.append("")
    try:
        with path.open("a", encoding="utf-8") as handle:
            handle.write("\n".join(block) + "\n")
    except OSError:
        pass


def parse_discovered(text: str) -> list[str]:
    """Pull the AI's own follow-up items out of the executor's final message."""
    if not text:
        return []
    items: list[str] = []
    collecting = False
    for raw in text.splitlines():
        line = raw.strip()
        if line.upper().startswith("CHECKLIST:"):
            collecting = True
            rest = line.split(":", 1)[1].strip().lstrip("-* ").strip()
            if rest and rest.lower() not in {"none", "هیچ", "-"}:
                items.append(rest)
            continue
        if not collecting:
            continue
        if line.startswith(("-", "*", "•")):
            item = line.lstrip("-*• ").strip()
            if item.lower() not in {"none", "هیچ"}:
                items.append(item)
        elif line:
            break
    return [item for item in items if item][:5]


def write_checklist(project, steps, store) -> None:
    """Rebuild CHECKLIST.md from plan + live state (idempotent)."""
    data = store.data
    counts = store.counts()
    lines = [
        f"# چک‌لیست پروژه: {project.name}",
        "",
        f"> آخرین به‌روزرسانی: {_stamp()} — خودکار ساخته می‌شود، دستی ویرایش نکن.",
        f"> وضعیت: **{PHASE_FA.get(data.get('phase'), data.get('phase'))}**"
        f" | {counts['passed']} از {counts['total']} مرحله قبول",
        "",
        "## ۱. مراحل",
        "",
    ]
    for step in steps:
        state = store.step(step.id)
        mark = "x" if state["status"] == "passed" else " "
        commit = f" — کامیت `{state['commit']}`" if state.get("commit") else ""
        attempts = state["attempts"] or 0
        lines.append(
            f"- [{mark}] **{step.id}** {step.title} — "
            f"{STATUS_FA.get(state['status'], state['status'])}{commit}"
            f" (تلاش: {attempts})"
        )

    lines += ["", "## ۲. معیارهای قبولی و بررسی‌های ماشینی", ""]
    for step in steps:
        state = store.step(step.id)
        lines.append(f"### {step.id} — {step.title}")
        passed = state["status"] == "passed"
        for item in step.acceptance:
            lines.append(f"- [{'x' if passed else ' '}] {item}")
        for check in state.get("checks") or []:
            lines.append(
                f"- [{'x' if check['ok'] else ' '}] `{check['name']}` — {check['detail'][:160]}"
            )
        lines.append("")

    open_gaps = [
        (sid, gap)
        for sid, state in data["steps"].items()
        for gap in (state.get("gaps") or [])
        if state["status"] in {"failed", "blocked", "unreviewed"}
    ]
    lines += ["## ۳. ایرادهای باز (از دید داور و بررسی ماشینی)", ""]
    if open_gaps:
        for sid, gap in open_gaps:
            lines.append(f"- **{sid}**: {gap}")
    else:
        lines.append("- چیزی باز نیست.")
    lines.append("")

    discovered = data.get("checklist_discovered") or []
    lines += ["## ۴. موارد کشف‌شده در اجرا (پیشنهاد خودِ هوش مصنوعی)", ""]
    if discovered:
        for item in discovered:
            lines.append(f"- {item.get('text')}  \n  <sub>{item.get('step')} — {item.get('ts')}</sub>")
    else:
        lines.append("- چیزی ثبت نشده.")
    lines.append("")

    try:
        project.doc("checklist").write_text("\n".join(lines), encoding="utf-8")
    except OSError:
        pass
