"""Windows CI discriminator: run one named test module in a controlled process group."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE = sys.argv[1] if len(sys.argv) > 1 else "tests.test_scheduler"
if not MODULE.startswith("tests."):
    MODULE = "tests." + MODULE
SLUG = MODULE.replace(".", "-")
OUT = ROOT / "artifacts" / f"ci-module-{SLUG}.json"
LOG = ROOT / "artifacts" / f"ci-module-{SLUG}.log"


def main() -> int:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    started = time.time()
    record = {
        "module": MODULE,
        "started": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "parent_pid": os.getpid(),
        "platform": sys.platform,
        "python": sys.version.split()[0],
        "cwd": str(ROOT),
        "child_pid": None,
        "child_process_group": True,
        "parent_interrupted": False,
        "child_returncode": None,
        "seconds": None,
        "threads_before": threading.active_count(),
        "threads_after": None,
        "error": "",
    }
    proc = None
    with LOG.open("w", encoding="utf-8", errors="replace") as log:
        log.write(f"module={MODULE}\nparent_pid={os.getpid()}\nstarted={record['started']}\n")
        log.flush()
        flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        try:
            proc = subprocess.Popen(
                [sys.executable, "-m", "unittest", MODULE, "-v"],
                cwd=str(ROOT),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=flags,
            )
            record["child_pid"] = proc.pid
            output, _ = proc.communicate(timeout=600)
            record["child_returncode"] = proc.returncode
            log.write(output or "")
        except KeyboardInterrupt:
            record["parent_interrupted"] = True
            record["error"] = traceback.format_exc()[-4000:]
            try:
                record["child_returncode"] = proc.poll() if proc else None
            except Exception:  # noqa: BLE001
                pass
        except Exception as exc:  # noqa: BLE001
            record["error"] = f"{type(exc).__name__}: {exc}"
        finally:
            record["seconds"] = round(time.time() - started, 2)
            record["threads_after"] = threading.active_count()
    OUT.write_text(json.dumps(record, ensure_ascii=True, indent=2), encoding="utf-8")
    print(json.dumps(record, ensure_ascii=True, indent=2), flush=True)
    return 0 if record["child_returncode"] == 0 and not record["parent_interrupted"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
