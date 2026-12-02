"""تست بازتعریف نقش اولاما به «مشاور»:

وقتی چک‌های ماشینی سبزند، حکم منفی داور نباید مرحله را رد کند؛
فقط باید به‌عنوان «توصیه» ثبت شود و مرحله pass و کامیت شود.
"""

import json
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path("projects/advisor-test")
ROOT.mkdir(parents=True, exist_ok=True)
(ROOT / "workspace").mkdir(parents=True, exist_ok=True)
(ROOT / "workspace" / "hello.txt").write_text("سلام", encoding="utf-8")

config = {
    "goal_file": "goal.md", "plan_file": "plan.json", "workspace": "workspace", "state_dir": "state",
    "executor": {"mode": "dsh"},
    "judge": {"enabled": True, "model": "qwen3:8b", "mode": "advisor"},
    "limits": {"max_attempts_per_step": 2, "max_total_minutes": 30},
    "git": {"enabled": True, "user_name": "supervisor", "user_email": "supervisor@local"},
}
(ROOT / "config.json").write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
(ROOT / "goal.md").write_text("# هدف: تست advisor\nیک فایل hello.txt بساز.\n", encoding="utf-8")
(ROOT / "plan.json").write_text(json.dumps({"steps": [{
    "id": "s1", "title": "ساخت hello.txt",
    "instruction": "فایل hello.txt با محتوای سلام بساز.",
    "acceptance": ["hello.txt موجود است"],
    "checks": [{"type": "file_exists", "name": "hello.txt", "path": "hello.txt"}],
}]}, ensure_ascii=False, indent=2), encoding="utf-8")

subprocess.run([sys.executable, "-m", "supervisor", "reset", "--project", "advisor-test", "--yes"],
               capture_output=True)
(ROOT / "workspace").mkdir(parents=True, exist_ok=True)
(ROOT / "workspace" / "hello.txt").write_text("سلام", encoding="utf-8")

from supervisor import loop  # noqa: E402
from supervisor.ollama import Judge  # noqa: E402
from supervisor.settings import Project  # noqa: E402


class FakeJudge(Judge):
    def verdict(self, digest, note=""):
        return {"verdict": "fail", "confidence": 0.1, "reason": "داور مخالف است", "gaps": ["فقط توصیه: فایل را خواناتر کن"]}


Judge.verdict = FakeJudge.verdict  # override for this process

project = Project("advisor-test")
summary = loop.tick(project)

assert summary["passed"] is True, f"expected pass, got {summary}"
assert summary.get("advisor"), "advisor note missing"
state = project.state_dir
st = json.loads((state / "state.json").read_text(encoding="utf-8"))
s1 = st["steps"]["s1"]
assert s1["status"] == "passed", s1
assert s1["advisor"] == ["فقط توصیه: فایل را خواناتر کن"], s1["advisor"]

print("PASS: با چک سبز، حکم منفی داور فقط «توصیه» شد و مرحله pass شد")
print("  advisor note:", s1["advisor"])
print("  commit:", s1["commit"])
