"""Probe: can the Supervisor SDK resume and message a DSH Web UI session?"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from supervisor.agent_adapters import DSHAdapter  # noqa: E402

SID = os.environ.get("ATTACH_SID", "session-ac18b951-f90e-4cd5-9e14-dd960bf8e31f")
TEXT = os.environ.get("ATTACH_TEXT", "Reply with exactly ATTACH-OK. Do not modify any files.")
OUT = ROOT / "artifacts" / "review2" / os.environ.get("ATTACH_OUT", "dsh-attach-probe.json")


def main() -> int:
    adapter = DSHAdapter()
    session = {
        "session_id": SID,
        "workspace": str(ROOT),
        "config": {
            "dsh_home": str(Path.home() / ".dsh"),
            "provider": "deepseek-official",
            "model": "deepseek-flash",
        },
    }
    record = {"session_id": SID, "dsh_home": session["config"]["dsh_home"],
              "workspace": str(ROOT), "started": time.time(), "steps": []}
    try:
        record["steps"].append({"step": "start", "result": adapter.start(session, ROOT)})
        record["steps"].append({"step": "resume", "result": adapter.resume(session, ROOT)})
        hold_s = float(os.environ.get("ATTACH_HOLD_SECONDS", "0") or 0)
        if hold_s > 0:
            record["steps"].append({"step": "holding", "seconds": hold_s})
            OUT.parent.mkdir(parents=True, exist_ok=True)
            OUT.write_text(json.dumps(record, ensure_ascii=True, indent=2), encoding="utf-8")
            time.sleep(hold_s)
            record["steps"].append({"step": "hold_done"})
            OUT.write_text(json.dumps(record, ensure_ascii=True, indent=2), encoding="utf-8")
            return 0
        record["steps"].append({
            "step": "status_before",
            "result": adapter.status(session),
        })
        result = adapter.send(
            session,
            "Reply with exactly ATTACH-OK. Do not modify any files." if TEXT is None else TEXT,
            timeout=120,
        )
        record["steps"].append({"step": "send", "result": result})
        record["steps"].append({"step": "status_after", "result": adapter.status(session)})
    except Exception as exc:  # noqa: BLE001
        import traceback
        record["error"] = f"{type(exc).__name__}: {exc}"
        record["traceback"] = traceback.format_exc()[-4000:]
    finally:
        try:
            adapter.close(session)
        except Exception:  # noqa: BLE001
            pass
        record["finished"] = time.time()
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(record, ensure_ascii=True, indent=2), encoding="utf-8")
        print(json.dumps(record, ensure_ascii=True, indent=2))
    return 0 if record.get("error") is None else 1


if __name__ == "__main__":
    raise SystemExit(main())
