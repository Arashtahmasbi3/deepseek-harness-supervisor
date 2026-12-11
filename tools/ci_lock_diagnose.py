"""Diagnose lock-owner cleanup without changing lock behavior."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from supervisor.locks import (  # noqa: E402
    ProjectBusy, ProjectLockManager, _pid_alive, _process_start_time,
)

OUT = ROOT / "artifacts" / "ci-lock-cleanup.json"


def main() -> int:
    record: dict = {
        "platform": sys.platform,
        "python": sys.version.split()[0],
        "parent_pid": os.getpid(),
        "stages": [],
    }
    tmp = Path(tempfile.mkdtemp(prefix="diag-lock-"))
    project_dir = tmp / "t"
    project_dir.mkdir()
    project = SimpleNamespace(name="t", dir=project_dir)
    manager = ProjectLockManager(root=tmp, lease_s=30)
    code = (
        "import sys,time; from pathlib import Path; from types import SimpleNamespace; "
        "from supervisor.locks import ProjectLockManager; "
        "p=SimpleNamespace(name='t', dir=Path(sys.argv[1])); "
        "m=ProjectLockManager(root=Path(sys.argv[2]), lease_s=30); "
        "h=m.acquire(p, mode='holder'); print('LOCKED', flush=True); time.sleep(30)"
    )
    child = None
    try:
        child = subprocess.Popen(
            [sys.executable, "-c", code, str(project_dir), str(tmp)],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            encoding="utf-8", errors="replace",
            creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
        )
        line = child.stdout.readline().strip() if child.stdout else ""
        meta_path = project_dir / ".supervisor-lock" / "meta.json"
        meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {}
        record["stages"].append({
            "stage": "acquired",
            "line": line,
            "child_pid": child.pid,
            "child_poll": child.poll(),
            "child_alive": _pid_alive(child.pid),
            "child_start": _process_start_time(child.pid),
            "meta": meta,
        })
        try:
            manager.acquire(project, mode="second")
            record["stages"].append({"stage": "second_acquire", "unexpected": "succeeded"})
        except ProjectBusy as exc:
            record["stages"].append({"stage": "second_acquire", "expected_busy": str(exc)})
        try:
            child.kill()
        except OSError as exc:
            record["stages"].append({"stage": "kill", "error": str(exc)})
        try:
            child.wait(timeout=10)
        except (subprocess.TimeoutExpired, OSError) as exc:
            record["stages"].append({"stage": "wait", "error": str(exc)})
        meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {}
        record["stages"].append({
            "stage": "after_cleanup",
            "child_poll": child.poll(),
            "child_alive": _pid_alive(child.pid),
            "child_start": _process_start_time(child.pid),
            "meta": meta,
        })
        try:
            handle = manager.acquire(project, mode="after_cleanup", lease_s=2)
            record["stages"].append({"stage": "reacquire", "ok": True, "run_id": handle.run_id})
            handle.release()
        except Exception as exc:  # noqa: BLE001
            record["stages"].append({"stage": "reacquire", "error": str(exc),
                                     "traceback": traceback.format_exc()[-2000:]})
    except Exception as exc:  # noqa: BLE001
        record["error"] = f"{type(exc).__name__}: {exc}"
        record["traceback"] = traceback.format_exc()[-4000:]
    finally:
        if child is not None:
            try:
                child.kill()
                child.wait(timeout=5)
            except Exception:  # noqa: BLE001
                pass
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(record, ensure_ascii=True, indent=2), encoding="utf-8")
    print(json.dumps(record, ensure_ascii=True, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
