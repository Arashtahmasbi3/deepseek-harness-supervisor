"""Windows lock recovery probe: live owner is protected, dead owner is reclaimable."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from supervisor import locks  # noqa: E402

OUT = ROOT / "artifacts" / "review2" / "lock-recovery-probe.json"


def main() -> int:
    root = Path(tempfile.mkdtemp(prefix="lock-probe-"))
    project_dir = root / "projects" / "p"
    workspace = project_dir / "workspace"
    workspace.mkdir(parents=True)
    project = SimpleNamespace(name="p", dir=project_dir)
    manager = locks.ProjectLockManager(root=root, lease_s=30)
    code = (
        "import sys,time; from pathlib import Path; from types import SimpleNamespace; "
        "from supervisor.locks import ProjectLockManager; "
        "p=SimpleNamespace(name='p', dir=Path(sys.argv[1])); "
        "m=ProjectLockManager(root=Path(sys.argv[2]), lease_s=30); "
        "h=m.acquire(p, mode='holder'); print('LOCKED', flush=True); time.sleep(30)"
    )
    child = subprocess.Popen(
        [sys.executable, "-c", code, str(project_dir), str(root)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        encoding="utf-8", errors="replace",
        creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
    )
    record = {"platform": sys.platform, "parent_pid": os.getpid(),
              "child_pid": child.pid, "steps": []}
    try:
        line = child.stdout.readline().strip() if child.stdout else ""
        record["steps"].append({"step": "child_acquired", "line": line,
                                "alive": locks._pid_alive(child.pid)})
        try:
            manager.acquire(project, mode="test")
            record["steps"].append({"step": "live_owner", "unexpected": "stolen"})
        except locks.ProjectBusy as exc:
            record["steps"].append({"step": "live_owner", "protected": str(exc)})
        child.kill()
        child.wait(timeout=10)
        time.sleep(0.2)
        record["steps"].append({"step": "child_reaped",
                                "poll": child.poll(),
                                "alive": locks._pid_alive(child.pid)})
        handle = manager.acquire(project, mode="recovery", lease_s=2)
        record["steps"].append({"step": "dead_owner_recovered", "run_id": handle.run_id})
        handle.release()
    finally:
        if child.poll() is None:
            child.kill()
        record["finished"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        record["ok"] = (
            len(record["steps"]) == 4
            and "protected" in record["steps"][1]
            and record["steps"][2]["poll"] is not None
            and "run_id" in record["steps"][3]
        )
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(record, ensure_ascii=True, indent=2), encoding="utf-8")
        print(json.dumps(record, ensure_ascii=True, indent=2))
    return 0 if record["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
