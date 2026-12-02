"""Plan loading and static validation."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

CHECK_TYPES = {"file_exists", "file_contains", "command", "git_scope"}


@dataclass
class Step:
    id: str
    title: str
    instruction: str
    acceptance: list[str] = field(default_factory=list)
    checks: list[dict] = field(default_factory=list)
    command: str = ""
    notes: str = ""
    aspects: list[str] = field(default_factory=list)

    @staticmethod
    def from_dict(raw: dict, index: int) -> "Step":
        return Step(
            id=str(raw.get("id") or f"s{index + 1}"),
            title=str(raw.get("title") or "").strip(),
            instruction=str(raw.get("instruction") or "").strip(),
            acceptance=[str(x) for x in (raw.get("acceptance") or [])],
            checks=list(raw.get("checks") or []),
            command=str(raw.get("command") or ""),
            notes=str(raw.get("notes") or ""),
            aspects=[str(x) for x in (raw.get("aspects") or [])],
        )

    def public(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "instruction": self.instruction,
            "acceptance": self.acceptance,
            "checks": self.checks,
            "command": self.command,
        }


def load_plan(project) -> tuple[dict, list[Step]]:
    path: Path = project.plan_path
    if not path.is_file():
        raise SystemExit(f"plan not found: {path}")
    raw = json.loads(path.read_text(encoding="utf-8-sig"))
    steps = [Step.from_dict(item, i) for i, item in enumerate(raw.get("steps") or [])]
    return raw, steps


def warnings(project, steps: list[Step]) -> list[str]:
    """Non-fatal plan smells: the plan runs, but quality/trust drops."""
    out: list[str] = []
    for step in steps:
        label = f"step {step.id}"
        if not step.checks:
            out.append(f"{label}: no machine checks — only the local judge gates it")
        if step.checks and not any(c.get("type") == "command" for c in step.checks):
            out.append(f"{label}: no 'command' check — nothing is actually executed")
        ambiguous = ("بهتر", "بهینه", "تمیز", "خوب", "زیبا", "مناسب")
        for item in step.acceptance:
            if any(word in item for word in ambiguous) and not any(
                kw in item for kw in ("تعداد", "کمتر", "بیشتر", "پاس", "exit", "وجود", "دقیق")
            ):
                out.append(f"{label}: acceptance looks subjective → {item!r}")
    if len(steps) > 12:
        out.append(f"plan has {len(steps)} steps — consider splitting into phases")
    return out


def validate(project, steps: list[Step]) -> list[str]:
    errors: list[str] = []
    if not steps:
        errors.append("plan has no steps")
    seen: set[str] = set()
    script_mode = (project.section("executor").get("mode") or "script") == "script"
    for step in steps:
        label = f"step {step.id}"
        if step.id in seen:
            errors.append(f"{label}: duplicate id")
        seen.add(step.id)
        if not step.title:
            errors.append(f"{label}: empty title")
        if not step.instruction:
            errors.append(f"{label}: empty instruction")
        if not step.acceptance:
            errors.append(f"{label}: no acceptance criteria")
        if not step.checks:
            errors.append(f"{label}: no machine checks (at least one required)")
        for check in step.checks:
            kind = check.get("type")
            if kind not in CHECK_TYPES:
                errors.append(f"{label}: unknown check type {kind!r}")
            elif kind == "command" and not check.get("run"):
                errors.append(f"{label}: command check without 'run'")
            elif kind in {"file_exists", "file_contains"} and not check.get("path"):
                errors.append(f"{label}: {kind} check without 'path'")
            elif kind == "git_scope" and not check.get("allow"):
                errors.append(f"{label}: git_scope check without 'allow'")
        if script_mode and not step.command:
            errors.append(f"{label}: script executor needs a 'command'")
    return errors
