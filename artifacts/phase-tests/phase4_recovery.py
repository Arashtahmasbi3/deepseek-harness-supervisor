"""Real Phase 4 recovery proof: Supervisor restart -> same DSH Session resumes."""
from __future__ import annotations

import json
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from supervisor.agent_comm import AgentCommunicationLayer  # noqa: E402
from supervisor.settings import load_dotenv  # noqa: E402

OUT = ROOT / "artifacts" / "phase-tests" / "phase4-recovery.json"


def main() -> int:
    base = Path(tempfile.mkdtemp(prefix="phase4-recovery-"))
    workspace = base / "workspace"
    workspace.mkdir(parents=True)
    queue = base / "logs" / "queue.sqlite"
    sessions = base / "logs" / "sessions.json"
    config = {"dsh_home": str(base / "dsh-home"), "profile": "sdk",
              "provider": "deepseek-official", "model": "deepseek-flash",
              "permission_mode": "workspace-write"}

    first = AgentCommunicationLayer(root=base, queue_path=queue, sessions_path=sessions)
    started = time.time()
    first_result = first.dispatch(
        "phase4-mission", "phase4-task-1",
        "Reply with exactly RECOVERY-A and nothing else.",
        workspace=workspace, timeout=120, config=config,
    )
    sid = first_result.get("session_id") or ""
    first.close(sid)
    first_elapsed = time.time() - started

    second = AgentCommunicationLayer(root=base, queue_path=queue, sessions_path=sessions)
    recover = second.recover(sid, workspace)
    reply = second.send_message(
        sid, "Without tools, what exact string did I ask you to reply with?",
        timeout=120, task_id="phase4-task-2",
    )
    second.close(sid)
    record = {
        "ok": bool(recover.get("ok") and reply.get("ok")
                   and "RECOVERY-A" in str(reply.get("final") or "")),
        "session_id": sid,
        "first_elapsed_s": round(first_elapsed, 1),
        "first_final": first_result.get("final"),
        "recover": recover,
        "second_final": reply.get("final"),
        "second_session_id": reply.get("session_id"),
        "workspace": str(workspace),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(record, ensure_ascii=False, indent=2)[:8000])
    return 0 if record["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
