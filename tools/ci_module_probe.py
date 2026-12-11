"""Windows CI discriminator: run one test module in a controlled process group."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts" / "ci-module-probe.json"
LOG = ROOT / "artifacts" / "ci-module-probe.log"


def main() -> int:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "started": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "parent_pid": os.getpid(),
        "platform": sys.platform,
        "python": sys.version,
        "cwd": str(ROOT),
        "child_pid": None,
        "child_process_group": True,
        "parent_interrupted": False,
        "child_returncode": None,
        "seconds": None,
        "error": "",
    }
    started = time.time()
    with LOG.open("w", encoding="utf-8", errors="replace") as log:
        log.write(f"parent_pid={os.getpid()}\nstarted={record['started']}\n")
        log.flush()
        flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        try:
            proc = subprocess.Popen(
                [sys.executable, "-m", "unittest", "tests.test_scheduler", "-v"],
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
                record["child_returncode"] = proc.poll()
            except Exception:
                pass
        except Exception as exc:  # noqa: BLE001
            record["error"] = f"{type(exc).__name__}: {exc}"
        finally:
            record["seconds"] = round(time.time() - started, 2)
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(record, ensure_ascii=False, indent=2))
    return 0 if record["child_returncode"] == 0 and not record["parent_interrupted"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
