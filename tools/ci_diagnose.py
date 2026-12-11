"""Small Windows CI diagnostic: run fragile modules separately with raw child logs."""
from __future__ import annotations

import faulthandler
import json
import os
import signal
import subprocess
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "artifacts" / "ci-diagnose"
OUT = ROOT / "artifacts" / "ci-diagnose.json"
MODULES = [
    "tests.test_scheduler",
    "tests.test_phase1",
    "tests.test_projects_api",
]


def _write(records: list[dict]) -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(".tmp")
    tmp.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, OUT)


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    faulthandler.enable()
    sig_log = OUT_DIR / "parent-sigint.txt"
    try:
        faulthandler.register(signal.SIGINT, file=str(sig_log), all_threads=True)
    except (AttributeError, OSError):
        pass
    records: list[dict] = [{
        "phase": "start",
        "pid": os.getpid(),
        "platform": sys.platform,
        "python": sys.version,
        "cwd": str(ROOT),
        "ci": os.environ.get("CI", ""),
        "runner_os": os.environ.get("RUNNER_OS", ""),
    }]
    _write(records)
    for index, module in enumerate(MODULES):
        log_path = OUT_DIR / f"{index:02d}-{module.replace('.', '-')}.log"
        started = time.time()
        record = {
            "module": module,
            "started_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "pid": None,
            "returncode": None,
            "seconds": None,
            "parent_interrupted": False,
            "error": "",
            "log": str(log_path),
        }
        records.append(record)
        _write(records)
        print(f"\n=== diagnose {module} ===", flush=True)
        with log_path.open("w", encoding="utf-8", errors="replace") as log:
            log.write(f"module={module}\n")
            log.write(f"parent_pid={os.getpid()}\n")
            log.write(f"started={record['started_at']}\n")
            log.flush()
            try:
                proc = subprocess.Popen(
                    [sys.executable, "-m", "unittest", module, "-v"],
                    cwd=str(ROOT), stdout=log, stderr=subprocess.STDOUT,
                    env={**os.environ, "PYTHONFAULTHANDLER": "1"},
                )
                record["pid"] = proc.pid
                _write(records)
                print(f"[diagnose] {module} child_pid={proc.pid}", flush=True)
                try:
                    record["returncode"] = proc.wait(timeout=600)
                except KeyboardInterrupt:
                    record["parent_interrupted"] = True
                    record["error"] = traceback.format_exc()[-4000:]
                    try:
                        proc.terminate()
                    except OSError:
                        pass
                    try:
                        record["returncode"] = proc.wait(timeout=10)
                    except (OSError, subprocess.TimeoutExpired):
                        try:
                            proc.kill()
                        except OSError:
                            pass
            except KeyboardInterrupt:
                record["parent_interrupted"] = True
                record["error"] = traceback.format_exc()[-4000:]
            except Exception as exc:  # noqa: BLE001
                record["error"] = f"{type(exc).__name__}: {exc}"
            record["seconds"] = round(time.time() - started, 2)
            _write(records)
        print(f"[diagnose] {module} rc={record['returncode']} "
              f"{record['seconds']}s interrupted={record['parent_interrupted']}", flush=True)
    return 0 if all(item.get("returncode") == 0 for item in records[1:]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
