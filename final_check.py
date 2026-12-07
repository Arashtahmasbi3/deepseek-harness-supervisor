"""تست نهایی جامع ناظر — همهٔ اهداف کلی پروژه را می‌سنجد.

اجرا: python final_check.py
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")

RESULTS = []


def check(name: str, ok: bool, detail: str = "") -> None:
    RESULTS.append((name, bool(ok), detail))
    print(f"  {'✓' if ok else '✗'} {name}" + (f"  —  {detail}" if detail else ""))


def run(cmd, timeout=120):
    return subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout)


def http_get(url, timeout=8):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return r.status, r.read().decode("utf-8", "replace")


def main() -> int:
    print("=" * 60)
    print("  ۱) تست‌های واحد + مدل MBT")
    print("=" * 60)
    r = run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-q"])
    check("unittest suite", "OK" in (r.stdout + r.stderr), (r.stdout + r.stderr).strip().splitlines()[-1] if (r.stdout + r.stderr).strip() else "")

    print("=" * 60)
    print("  ۲) اعتبارسنجی پلن‌های نمونه")
    print("=" * 60)
    for name in ("demo", "live-demo", "market-x8", "expenses"):
        r = run([sys.executable, "-m", "supervisor", "validate", "--project", name])
        check(f"validate {name}", "plan ok" in r.stdout, r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr[:80])

    print("=" * 60)
    print("  ۳) آمادگی قاضی اولاما")
    print("=" * 60)
    r = run([sys.executable, "-m", "supervisor", "doctor", "--project", "demo"])
    check("ollama judge ready", "ready" in r.stdout, [l for l in r.stdout.splitlines() if "judge" in l][-1] if "judge" in r.stdout else r.stdout[:120])

    print("=" * 60)
    print("  ۴) پنل زندهٔ اولاما")
    print("=" * 60)
    try:
        status, _ = http_get("http://127.0.0.1:8771/status")
        check("panel /status", status == 200)
    except Exception as exc:  # noqa: BLE001
        check("panel /status", False, str(exc)[:80])
    try:
        status, body = http_get("http://127.0.0.1:8771/")
        check("panel page", status == 200 and "ناظر اولاما" in body)
    except Exception as exc:  # noqa: BLE001
        check("panel page", False, str(exc)[:80])

    print("=" * 60)
    print("  ۵) sandbox فرمان‌ها")
    print("=" * 60)
    from supervisor import sandbox, evidence
    check("blocked_command", evidence.blocked_command("rm -rf /") != "" and evidence.blocked_command("echo hi") == "")
    if sandbox.supported():
        r = sandbox.run('python -c "print(1)"', cwd=str(ROOT), timeout=30)
        check("simple cmd runs", r.returncode == 0)
        r2 = sandbox.run('python -c "import subprocess,sys; subprocess.run([sys.executable,\'-c\',\'print(1)\'])"', cwd=str(ROOT), timeout=30)
        check("spawn-child blocked", r2.returncode != 0)

    print("=" * 60)
    print("  ۶) چرخهٔ کامل نظارت‌شده (چک ماشینی → داوری واقعی → commit)")
    print("=" * 60)
    from supervisor import loop as loop_mod
    import supervisor.settings as settings
    from supervisor import activity as act_mod

    before = len(act_mod.recent())
    tmp = Path(tempfile.mkdtemp(prefix="final-check-"))
    settings.ROOT = tmp
    proj = tmp / "projects" / "t"
    (proj / "workspace").mkdir(parents=True)
    (proj / "workspace" / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    (proj / "workspace" / "test_calc.py").write_text("import unittest\nfrom calc import add\nclass T(unittest.TestCase):\n    def test_add(self):\n        self.assertEqual(add(2, 3), 5)\n", encoding="utf-8")
    (proj / "workspace" / "README.md").write_text("# calc\nadd(2,3)\n", encoding="utf-8")
    (proj / "config.json").write_text(json.dumps({
        "goal_file": "goal.md", "plan_file": "plan.json", "workspace": "workspace", "state_dir": "state",
        "executor": {"mode": "dsh"}, "judge": {"enabled": True, "model": "qwen3:8b", "mode": "advisor"},
        "limits": {"max_attempts_per_step": 2, "max_total_minutes": 30},
        "git": {"enabled": True, "user_name": "t", "user_email": "t@t"},
    }, ensure_ascii=False), encoding="utf-8")
    (proj / "goal.md").write_text("# goal\n", encoding="utf-8")
    (proj / "plan.json").write_text(json.dumps({"steps": [
        {"id": "s1", "title": "calc", "instruction": "calc.py", "acceptance": ["add"], "checks": [
            {"type": "file_exists", "name": "calc.py", "path": "calc.py"},
            {"type": "command", "name": "add", "run": "{PY} -c \"from calc import add; assert add(2,3)==5\"", "expect_exit": 0}]},
        {"id": "s2", "title": "test", "instruction": "test", "acceptance": ["test"], "checks": [
            {"type": "command", "name": "unittest", "run": "{PY} -m unittest discover -q", "expect_exit": 0}]},
        {"id": "s3", "title": "readme", "instruction": "readme", "acceptance": ["readme"], "checks": [
            {"type": "file_contains", "name": "readme", "path": "README.md", "pattern": "add\\(2,3\\)"}]},
    ]}, ensure_ascii=False), encoding="utf-8")

    from supervisor.settings import Project
    passed = 0
    for _ in range(3):
        s = loop_mod.tick(Project("t"))
        if s.get("passed"):
            passed += 1
    st = json.loads((proj / "state" / "state.json").read_text(encoding="utf-8"))
    commits = sum(1 for x in st["steps"].values() if x.get("commit"))
    new_events = len(act_mod.recent()) - before
    check("3/3 گام قبول", passed == 3, f"{passed}/3")
    check("3 کامیت", commits == 3, f"{commits} commits")
    check("۳ داوری در پنل", new_events >= 3, f"{new_events} judge events")

    print("=" * 60)
    print("  خلاصه")
    print("=" * 60)
    total = len(RESULTS)
    ok = sum(1 for _, o, _ in RESULTS if o)
    for name, o, detail in RESULTS:
        print(f"  [{'✓' if o else '✗'}] {name}")
    print(f"\nنتیجه: {ok}/{total} چک پاس شد")
    return 0 if ok == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
