"""Run each unittest module in its own process.

Windows CI has been observed to deliver console interrupts across process/thread
tests when the whole suite shares one interpreter. Module isolation keeps a
faulty child from poisoning the next module and makes the failing module obvious.
"""
from __future__ import annotations

import subprocess
import sys
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS = ROOT / "tests"


def main() -> int:
    modules = sorted(
        f"tests.{path.stem}"
        for path in TESTS.glob("test_*.py")
        if path.name != "__init__.py"
    )
    log_dir = ROOT / "artifacts" / "isolated-tests"
    log_dir.mkdir(parents=True, exist_ok=True)
    failed: list[tuple[str, int]] = []
    for module in modules:
        print(f"\n=== {module} ===", flush=True)
        flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) if os.name == "nt" else 0
        result = subprocess.run(
            [sys.executable, "-m", "unittest", module, "-v"],
            cwd=str(ROOT),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=flags,
        )
        log_path = log_dir / (module.replace(".", "-") + ".log")
        log_path.write_text(result.stdout or "", encoding="utf-8", errors="replace")
        print(f"[isolated-tests] {module} rc={result.returncode} log={log_path.name}",
              flush=True)
        if result.returncode != 0:
            failed.append((module, result.returncode))
            print(f"[isolated-tests] FAIL {module} ({result.returncode})", flush=True)
            break
    if failed:
        print(f"[isolated-tests] {failed[0][0]} failed; stopping", flush=True)
        return failed[0][1] or 1
    print(f"\n[isolated-tests] {len(modules)} modules passed", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
