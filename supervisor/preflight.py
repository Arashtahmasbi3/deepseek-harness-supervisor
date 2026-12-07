"""Fail-fast preflight for the local judge.

Before this module, a missing Ollama model silently turned every step into a
"machine checks only" decision in advisor mode. The operator could not tell the
difference between a reviewed pass and an unreviewed one.

`check()` is intentionally small and side-effect free except for one activity
event on failure; callers decide whether to block the run.
"""

from __future__ import annotations

from pathlib import Path

from . import activity
from .ollama import Judge


def check(judge_cfg: dict, use_judge: bool = True) -> tuple[bool, str]:
    """Return (ready, detail).

    - judge disabled / use_judge=False -> (True, "judge disabled")
    - require_model=False -> (True, "require_model=false")  # explicit opt-out
    - otherwise ping Ollama and require the configured model to exist.
    """
    cfg = judge_cfg or {}
    if not use_judge or not cfg.get("enabled", True):
        return True, "judge disabled"
    if not cfg.get("require_model", True):
        return True, "require_model=false"

    judge = Judge(cfg)
    ok, detail = judge.ping()
    if not ok:
        # Record it so the activity panel shows *why* nothing was judged.
        kind = "model_missing" if "missing" in str(detail).lower() else "preflight"
        activity.end(kind, judge.model, False, "error", 0.0, 0.0, detail)
    return ok, detail


def write_action(project, step_id: str, title: str, detail: str, preview: bool = False) -> Path:
    """Write NEXT-ACTION.md (or .preview.md) for a blocked preflight."""
    name = "NEXT-ACTION.preview.md" if preview else "NEXT-ACTION.md"
    text = "\n".join(
        [
            "# داور در دسترس نیست",
            "",
            f"مرحلهٔ {step_id} — {title} بدون بازبینی ماند؛ **هیچ تلاشی مصرف نشد**.",
            "",
            f"`{str(detail)[:400]}`",
            "",
            "این یک خطای زیرساخت است، نه شکست کار. برای رفع:",
            "",
            "```powershell",
            "ollama list",
            f"python -m supervisor doctor --project {project.name}",
            "```",
            "",
            "بعد از برگشتن مدل، دوباره اجرا کن:",
            "",
            "```powershell",
            f"python -m supervisor loop --project {project.name}",
            f"python -m supervisor run  --project {project.name}",
            "```",
            "",
        ]
    )
    target = project.state_dir / name
    target.write_text(text, encoding="utf-8")
    return target
