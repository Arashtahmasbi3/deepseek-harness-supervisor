"""Real Phase 5 proof: DSH finds and fixes a deterministic bug in one Session.

Runs only in a temporary project; no production data. Requires DEEPSEEK_API_KEY.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from supervisor.acceptance import AcceptanceStore  # noqa: E402
from supervisor.correction import ClosedLoopCorrector  # noqa: E402
from supervisor.plan import Step  # noqa: E402
from supervisor.settings import Project, load_dotenv  # noqa: E402

OUT = ROOT / "artifacts" / "phase-tests" / "phase5-real-dsh.json"


def main() -> int:
    base = Path(tempfile.mkdtemp(prefix="phase5-dsh-"))
    project_dir = base / "projects" / "bugfix"
    workspace = project_dir / "workspace"
    state = project_dir / "state"
    workspace.mkdir(parents=True)
    state.mkdir(parents=True)
    (project_dir / "goal.md").write_text(
        "Fix the add function so add(2, 3) returns 5.", encoding="utf-8"
    )
    (workspace / "calc.py").write_text(
        "def add(a, b):\n    return a - b\n", encoding="utf-8"
    )
    (workspace / "test_calc.py").write_text(
        "from calc import add\nassert add(2, 3) == 5\n", encoding="utf-8"
    )
    (project_dir / "config.json").write_text(json.dumps({
        "executor": {
            "mode": "dsh", "adapter": "persistent",
            "dsh_home": str(base / "dsh-home"),
            "permission_mode": "workspace-write",
            "approval_policy": "never",
            "timeout_s": 240,
        },
        "judge": {"enabled": False},
        "git": {"enabled": False},
        "tests": {"enabled": False},
        "reviewers": {"enabled": False},
        "correction": {"enabled": True, "max_attempts": 2},
        "quality": {"require_command_check": True, "judge_high_confidence_veto": True},
    }, ensure_ascii=False), encoding="utf-8")
    step = Step.from_dict({
        "id": "fix-add", "title": "Fix add", "instruction": "Fix calc.add",
        "acceptance": ["add(2, 3) == 5"],
        "checks": [{"type": "command", "run": "python -c \"from calc import add; assert add(2,3)==5\""}],
        "file_scope": ["calc.py"],
    }, 0)
    project = Project("bugfix", root=base)
    (project_dir / "plan.json").write_text(json.dumps({"steps": [step.public()]},
                                                       ensure_ascii=False), encoding="utf-8")
    AcceptanceStore(project).sync([step.public()])
    started = time.time()
    result = ClosedLoopCorrector(
        project, step, max_attempts=2, timeout=240, producer="dsh"
    ).run()
    final = (workspace / "calc.py").read_text(encoding="utf-8")
    record = {
        "ok": bool(result.get("accepted")),
        "elapsed_s": round(time.time() - started, 1),
        "accepted": result.get("accepted"),
        "escalated": result.get("escalated"),
        "reason": result.get("reason"),
        "session_id": result.get("session_id"),
        "revisions": result.get("revisions"),
        "calc_py": final,
        "workspace": str(workspace),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(record, ensure_ascii=False, indent=2)[:12000])
    return 0 if record["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
