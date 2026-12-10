"""Shared decision logic used by both `loop` and `runner`.

The machine checks (plus the executor exit, for `runner`) are the real gate.
Ollama is an advisor by default: a negative verdict on green checks is recorded
as a note, never as a rejection, and a down judge never blocks progress.
"""

from __future__ import annotations


def decide(judge_cfg: dict, deterministic_ok: bool, verdict: dict | None, judge_error=None) -> tuple[bool, list[str]]:
    """Return (passed, advisor_note).

    `deterministic_ok` is the hard gate (machine checks, and for the runner also
    the executor exit). `verdict`/`judge_error` come from Ollama and only soften
    or advise — never harden — the outcome in advisor mode.
    """
    advisor_note: list[str] = []
    if not deterministic_ok:
        return False, advisor_note

    advisor_mode = judge_cfg.get("mode", "advisor") == "advisor"
    require_model = bool(judge_cfg.get("require_model", True))
    if advisor_mode:
        if judge_error:
            if require_model:
                # A missing judge is an infrastructure failure, not a work
                # failure. Do not let the step pass as if it was reviewed.
                return False, ["داور در دسترس نبود — مرحله بدون بازبینی است"]
            advisor_note = ["داور در دسترس نبود — مرحله فقط با چک ماشینی سنجیده شد"]
        elif verdict and verdict.get("verdict") != "pass":
            advisor_note = (verdict.get("gaps") or [str(verdict.get("reason"))])[:3]
        return True, advisor_note

    # Legacy strict mode: the judge gates the step.
    min_conf = float(judge_cfg.get("min_confidence", 0.5))
    passed = verdict is None or (
        verdict.get("verdict") == "pass"
        and float(verdict.get("confidence") or 0) >= min_conf
        and not verdict.get("gaps")
    )
    return passed, advisor_note


def needs_human(project, verdict: dict | None) -> tuple[bool, str]:
    """A high-confidence negative judge verdict is a decision, not a retry."""
    if not verdict or verdict.get("verdict") == "pass":
        return False, ""
    quality = project.section("quality") if hasattr(project, "section") else {}
    if not quality.get("judge_high_confidence_veto", False):
        return False, ""
    threshold = float(quality.get("judge_veto_confidence", 0.8) or 0.8)
    confidence = float(verdict.get("confidence") or 0)
    if confidence < threshold:
        return False, ""
    return True, (
        "judge rejected with confidence "
        f"{confidence:.2f} >= {threshold:.2f}; human decision required"
    )
