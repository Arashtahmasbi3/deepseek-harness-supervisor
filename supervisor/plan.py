"""Plan loading and static validation."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from .security import _shell_metachar

CHECK_TYPES = {"file_exists", "file_contains", "command", "git_scope"}


class PlanInvalid(ValueError):
    """Raised when a plan must not be written (it would be unusable)."""

    def __init__(self, errors: list[str]):
        self.errors = list(errors)
        super().__init__("; ".join(self.errors))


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
    depends_on: list[str] = field(default_factory=list)
    file_scope: list[str] = field(default_factory=list)
    required_tests: list[str] = field(default_factory=list)
    risk: str = "medium"
    parallelizable: bool = True
    covers: list[str] = field(default_factory=list)
    estimate: dict = field(default_factory=dict)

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
            depends_on=[str(x) for x in (raw.get("depends_on") or raw.get("depends") or [])],
            file_scope=[str(x) for x in (raw.get("file_scope") or [])],
            required_tests=[str(x) for x in (raw.get("required_tests") or raw.get("tests") or [])],
            risk=str(raw.get("risk") or "medium"),
            parallelizable=bool(raw.get("parallelizable", True)),
            covers=[str(x) for x in (raw.get("covers") or [])],
            estimate=dict(raw.get("estimate") or {}),
        )

    def public(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "instruction": self.instruction,
            "acceptance": self.acceptance,
            "checks": self.checks,
            "command": self.command,
            "depends_on": self.depends_on,
            "file_scope": self.file_scope,
            "required_tests": self.required_tests,
            "risk": self.risk,
            "parallelizable": self.parallelizable,
            "covers": self.covers,
            "estimate": self.estimate,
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
        if step.required_tests and not any(
            str(check.get("type")) == "command" for check in step.checks
        ):
            errors.append(f"{label}: required_tests need a command check")
        quality_cfg = project.section("quality")
        if (
            quality_cfg.get("require_command_check", False)
            and step.file_scope
            and not any(str(check.get("type")) == "command" for check in step.checks)
        ):
            errors.append(f"{label}: code/file step needs a command check")
        for check in step.checks:
            kind = check.get("type")
            if kind not in CHECK_TYPES:
                errors.append(f"{label}: unknown check type {kind!r}")
            elif kind == "command" and not check.get("run"):
                errors.append(f"{label}: command check without 'run'")
            elif kind == "command" and _shell_metachar(str(check.get("run") or "")):
                errors.append(
                    f"{label}: command check contains shell chaining/redirection "
                    f"({_shell_metachar(str(check.get('run')))!r}); split it into independent checks"
                )
            elif kind in {"file_exists", "file_contains"} and not check.get("path"):
                errors.append(f"{label}: {kind} check without 'path'")
            elif kind == "git_scope" and not check.get("allow"):
                errors.append(f"{label}: git_scope check without 'allow'")
        if script_mode and not step.command:
            errors.append(f"{label}: script executor needs a 'command'")
        for dep in step.depends_on:
            if dep == step.id:
                errors.append(f"{label}: depends on itself")
    ids = {step.id for step in steps}
    seen_text: dict[str, str] = {}
    for step in steps:
        label = f"step {step.id}"
        if len(step.instruction) > 800:
            errors.append(f"{label}: instruction is too large ({len(step.instruction)} chars); split it")
        if len(step.acceptance) > 4:
            errors.append(f"{label}: too many acceptance criteria ({len(step.acceptance)}); split it")
        if len(step.checks) > 6:
            errors.append(f"{label}: too many machine checks ({len(step.checks)}); split it")
        if step.risk.lower() not in {"low", "medium", "high"}:
            errors.append(f"{label}: invalid risk {step.risk!r}")
        key = " ".join((step.title + " " + step.instruction).lower().split())
        if key in seen_text:
            errors.append(f"{label}: duplicate of {seen_text[key]}")
        else:
            seen_text[key] = step.id
        for dep in step.depends_on:
            if dep not in ids:
                errors.append(f"{label}: depends on unknown step {dep!r}")
        for path in step.file_scope:
            if not path.strip() or Path(path).is_absolute() or ".." in Path(path).parts:
                errors.append(f"{label}: file_scope entry escapes workspace: {path!r}")
    # Detect dependency cycles (only when all references exist).
    by_id = {step.id: step for step in steps}
    visiting: set[str] = set()
    visited: set[str] = set()

    def _walk(node: str) -> bool:
        if node in visiting:
            return False
        if node in visited or node not in by_id:
            return True
        visiting.add(node)
        for dep in by_id[node].depends_on:
            if dep in by_id and not _walk(dep):
                return False
        visiting.remove(node)
        visited.add(node)
        return True

    for step in steps:
        if not _walk(step.id):
            errors.append(f"step {step.id}: dependency cycle")
            break
    return errors
