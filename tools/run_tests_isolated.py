"""Run each unittest module in its own process.

Windows CI has been observed to deliver console interrupts across process/thread
tests when the whole suite shares one interpreter. Module isolation keeps a
faulty child from poisoning the next module and makes the failing module obvious.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS = ROOT / "tests"


def main() -> int:
    modules = sorted(
        f"tests.{path.stem}"
        for path in TESTS.glob("test_*.py")
        if path.name != "__init__.py"
    )
    failed: list[tuple[str, int]] = []
    for module in modules:
        print(f"\n=== {module} ===", flush=True)
        result = subprocess.run(
            [sys.executable, "-m", "unittest", module, "-v"],
            cwd=str(ROOT),
        )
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
