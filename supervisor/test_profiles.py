"""Test profiles and task-aware suite selection.

A profile is data, not code: a project declares its commands in `config.json`:

    "tests": {
      "profile": "python",
      "browser": {"url": "http://127.0.0.1:3000", "screenshot": "home"},
      "commands": {"unit": ["{PY} -m unittest discover -q"]}
    }

The orchestrator also auto-detects a profile and derives affected suites from
the changed files and the Task's declared tests.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

SUITE_ORDER = [
    "unit", "static", "dependency", "security", "integration", "api",
    "e2e", "migration", "data", "contract", "authz", "payment",
    "idempotency", "performance", "load", "ui", "visual", "browser", "regression",
]

DEFAULT_PROFILES = {
    "python": {
        "commands": {
            "unit": ["{PY} -m unittest discover -q"],
            "static": [],
            "dependency": [],
            "security": [],
            "integration": [],
            "e2e": [],
            "performance": [],
            "load": [],
        },
        "required": ["unit"],
    },
    "pytest": {
        "commands": {
            "unit": ["{PY} -m pytest -q"],
            "integration": ["{PY} -m pytest -q tests/integration"],
            "static": [],
            "dependency": [],
            "security": [],
        },
        "required": ["unit"],
    },
    "web": {
        "commands": {
            "unit": ["npm test -- --run"],
            "static": [],
            "dependency": [],
            "security": [],
            "integration": [],
            "e2e": [],
            "performance": [],
        },
        "required": ["unit"],
    },
    "api": {
        "commands": {
            "unit": ["{PY} -m pytest -q"],
            "integration": ["{PY} -m pytest -q tests/integration"],
            "api": ["{PY} -m pytest -q tests/api"],
            "static": [],
            "dependency": [],
            "security": [],
            "performance": [],
        },
        "required": ["unit"],
    },
    "node": {
        "commands": {
            "unit": ["npm test -- --run"],
            "static": [],
            "dependency": [],
            "security": [],
            "integration": [],
        },
        "required": ["unit"],
    },
    "generic": {
        "commands": {"unit": [], "static": [], "dependency": [], "security": []},
        "required": [],
    },
}

CHANGE_RULES = [
    ("ui", re.compile(r"(\.css|\.scss|\.sass|\.less|(^|/)(styles?|components?|ui)(/|$)|\.vue$|\.tsx$|\.jsx$)")),
    ("visual", re.compile(r"(\.css|\.scss|\.sass|\.less|(^|/)(styles?|components?|ui|pages?)(/|$))")),
    ("browser", re.compile(r"(\.html$|(^|/)(pages?|routes?|components?|e2e)(/|$)|playwright|cypress)")),
    ("api", re.compile(r"((^|/)(api|routes?|controllers?|handlers?|endpoints?)(/|$)|openapi|swagger|graphql)")),
    ("contract", re.compile(r"((^|/)(api|contracts?|schemas?)(/|$)|openapi|swagger|\.proto$)")),
    ("integration", re.compile(r"((^|/)(api|routes?|db|database|services?|integration)(/|$))")),
    ("authz", re.compile(r"(auth|security|permission|acl|jwt|oauth|session|login)", re.I)),
    ("security", re.compile(r"(auth|security|permission|acl|jwt|oauth|token|crypto|password|upload)", re.I)),
    ("migration", re.compile(r"(migrations?|alembic|schema\.sql|(^|/)db(/|$)|database|models?\.py|prisma)")),
    ("data", re.compile(r"(migrations?|alembic|schema\.sql|(^|/)db(/|$)|database|models?\.py|\.sql$)")),
    ("payment", re.compile(r"(payment|billing|checkout|stripe|invoice|refund|subscription)", re.I)),
    ("idempotency", re.compile(r"(payment|billing|checkout|stripe|invoice|webhook|idempot)", re.I)),
    ("performance", re.compile(r"(performance|benchmark|load|k6|locust)", re.I)),
    ("load", re.compile(r"(load|k6|locust|stress)", re.I)),
]


def detect_profile(project) -> str:
    cfg = project.section("tests") if hasattr(project, "section") else {}
    configured = str(cfg.get("profile") or "").strip()
    if configured in DEFAULT_PROFILES:
        return configured
    root = Path(project.workspace)
    if (root / "package.json").is_file():
        try:
            package = json.loads((root / "package.json").read_text(encoding="utf-8"))
            text = json.dumps(package).lower()
        except (OSError, ValueError):
            text = ""
        if "playwright" in text or "vite" in text or "react" in text or "next" in text:
            return "web"
        return "node"
    if (root / "pyproject.toml").is_file() or (root / "requirements.txt").is_file():
        text = ""
        for name in ("pyproject.toml", "requirements.txt"):
            try:
                text += (root / name).read_text(encoding="utf-8", errors="replace").lower()
            except OSError:
                pass
        if any(word in text for word in ("fastapi", "flask", "django", "starlette")):
            return "api"
        if "pytest" in text:
            return "pytest"
        return "python"
    if any(root.glob("*.py")):
        return "python"
    return "generic"


def profile_for(project) -> dict:
    name = detect_profile(project)
    base = json.loads(json.dumps(DEFAULT_PROFILES.get(name) or DEFAULT_PROFILES["generic"]))
    cfg = project.section("tests") if hasattr(project, "section") else {}
    commands = cfg.get("commands") or {}
    for key, value in commands.items():
        if isinstance(value, list):
            base.setdefault("commands", {})[key] = [str(item) for item in value]
    if isinstance(cfg.get("commands"), dict):
        for key, value in cfg["commands"].items():
            if isinstance(value, str):
                base.setdefault("commands", {})[key] = [value]
    base["profile"] = name
    base["required"] = list(cfg.get("required") or base.get("required") or [])
    return base


def affected_suites(step, files: list[str], profile: dict, *, regression: bool = False) -> list[dict]:
    """Return ordered suites with a reason for selection."""
    selected: dict[str, str] = {}
    for path in files:
        for suite, pattern in CHANGE_RULES:
            if pattern.search(path.replace("\\", "/")):
                selected.setdefault(suite, f"changed file {path}")
    required = [str(item) for item in (getattr(step, "required_tests", []) or [])]
    for suite in required:
        selected[suite] = "declared in step.required_tests"
    for suite in profile.get("required") or []:
        selected.setdefault(suite, "profile required suite")
    if regression:
        selected.setdefault("unit", "regression after revision")
        selected.setdefault("integration", "regression after revision")
    commands = profile.get("commands") or {}
    out = []
    for suite in SUITE_ORDER:
        if suite not in selected:
            continue
        out.append({
            "suite": suite,
            "reason": selected[suite],
            "commands": list(commands.get(suite) or []),
            "required": suite in (profile.get("required") or []) or suite in required,
        })
    return out
