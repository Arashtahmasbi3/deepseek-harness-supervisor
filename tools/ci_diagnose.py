"""Small Windows CI diagnostic: run the fragile modules separately and keep raw results."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULES = [
    "tests.test_scheduler",
    "tests.test_phase1",
    "tests.test_projects_api",
]
OUT = ROOT / "artifacts" / "ci-diagnose.json"


def main() -> int:
    records = []
    for module in MODULES:
        started = time.time()
        env = dict(os.environ)
        env["PYTHONFAULTHANDLER"] = "1"
        print(f"\n=== diagnose {module} ===", flush=True)
        result = subprocess.run(
            [sys.executable, "-m", "unittest", module, "-v"],
            cwd=str(ROOT), env=env,
        )
        records.append({
            "module": module,
            "returncode": result.returncode,
            "seconds": round(time.time() - started, 2),
        })
        print(f"[diagnose] {module} rc={result.returncode} "
              f"{records[-1]['seconds']}s", flush=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if all(item["returncode"] == 0 for item in records) else 1


if __name__ == "__main__":
    raise SystemExit(main())
