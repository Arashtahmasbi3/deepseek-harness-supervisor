"""Project discovery and configuration."""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

DEFAULTS = {
    "goal_file": "goal.md",
    "plan_file": "plan.json",
    "workspace": "workspace",
    "state_dir": "state",
    "files": {
        "master_prompt": "master-prompt.md",
        "changelog": "CHANGELOG.md",
        "checklist": "CHECKLIST.md",
    },
    "judge": {
        "enabled": True,        "require_model": True,
        "base_url": "http://127.0.0.1:11434",
        "model": "qwen3:4b",
        "num_ctx": 8192,
        "num_predict": 320,
        "temperature": 0.1,
        "keep_alive": "30m",
        "timeout_s": 240,
        "min_confidence": 0.5,
    },
    "executor": {
        "mode": "script",
        "adapter": "headless",
        "dsh_command": "",
        "dsh_home": "",
        "permission_mode": "workspace-write",
        "approval_policy": "never",
        "session_mode": "per_project",
        "timeout_s": 1800,
    },
    "watch": {
        "enabled": False,
        "require_ready": True,
    },
    "quality": {
        "require_command_check": True,
        "judge_high_confidence_veto": True,
        "judge_veto_confidence": 0.8,
        # Explicit opt-in for check commands that spawn child processes.
        # Default false preserves the one-process sandbox invariant.
        "allow_check_children": False,
    },
    "correction": {
        "enabled": False,
        "max_attempts": 3,
        "timeout_s": 300,
        "producer": "",
        "regression_commands": [],
        "static_commands": [],
        "security_commands": [],
    },
    "tests": {
        "enabled": False,
        "profile": "",
        "required": [],
        "allow_load": False,
        "allow_network": False,
        "isolated": False,
        "commands": {},
        "browser": {},
    },
    "release": {
        "quality_gate": False,
        "branch_per_step": False,
        "allow_push": False,
        "allow_merge": False,
        "allow_deploy": False,
    },
    "reviewers": {
        "enabled": False,
        "domains": [],
        "max_workers": 4,
        "max_changed_files": 40,
    },
    "budget": {
        "max_tokens": 0,
        "max_cost_usd": 0.0,
        "hard": True,
    },
    "limits": {
        "max_attempts_per_step": 2,
        "max_total_minutes": 120,
        "max_executor_calls": 60,
        "max_judge_calls": 60,
        "max_total_tokens": 0,
    },
    "git": {"enabled": True, "user_name": "supervisor", "user_email": "supervisor@local"},
    # followup: let the executor propose extra steps when it discovers leftovers.
    # Off by default; only meaningful for the real (dsh) executor.
    "followup": {
        "enabled": False,
        "max_rounds": 1,
        "max_new_steps": 3,
        "planner_timeout_s": 300,
    },
    # enabled=false means "never run this project automatically".
    "enabled": True,
    "disabled_reason": "",
}


def _deep_merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


def available_projects() -> list[str]:
    base = ROOT / "projects"
    if not base.is_dir():
        return []
    return sorted(p.name for p in base.iterdir() if (p / "config.json").is_file())


class Project:
    """One supervised project: config + plan + workspace + state."""

    def __init__(self, name: str, root: Path | None = None):
        self.name = name
        self.root = Path(root) if root else ROOT
        self.dir = self.root / "projects" / name
        if not self.dir.is_dir():
            raise SystemExit(f"project not found: {self.dir}")
        config_path = self.dir / "config.json"
        raw = {}
        if config_path.is_file():
            raw = json.loads(config_path.read_text(encoding="utf-8-sig"))
        self.cfg = _deep_merge(DEFAULTS, raw)

    def path(self, key: str) -> Path:
        value = Path(self.cfg[key])
        return value if value.is_absolute() else (self.dir / value)

    @property
    def goal_path(self) -> Path:
        return self.path("goal_file")

    @property
    def plan_path(self) -> Path:
        return self.path("plan_file")

    @property
    def workspace(self) -> Path:
        return self.path("workspace")

    @property
    def state_dir(self) -> Path:
        return self.path("state_dir")

    def doc(self, key: str) -> Path:
        """Path of a per-project document (master prompt / changelog / checklist)."""
        files = self.cfg.get("files") or {}
        name = files.get(key) or DEFAULTS["files"][key]
        return self.dir / name

    def ensure_dirs(self) -> None:
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.state_dir.mkdir(parents=True, exist_ok=True)

    def goal_text(self) -> str:
        try:
            return self.goal_path.read_text(encoding="utf-8").strip()
        except OSError:
            return ""

    def section(self, name: str) -> dict:
        return self.cfg.get(name, {}) or {}


def python_exe() -> str:
    return sys.executable


def load_dotenv(path: Path | None = None) -> dict[str, str]:
    """Read KEY=VALUE lines from the project .env file (never committed)."""
    target = path or (ROOT / ".env")
    values: dict[str, str] = {}
    try:
        text = target.read_text(encoding="utf-8")
    except OSError:
        return values
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def api_key() -> str:
    import os

    return os.environ.get("DEEPSEEK_API_KEY") or load_dotenv().get("DEEPSEEK_API_KEY", "")
