"""Natural-language goal intake with an explicit approval gate.

The user writes one sentence (or a short paragraph). This module:

1. stores the raw command and a mission id;
2. extracts goal / requirements / constraints / ambiguities / contradictions;
3. asks clarifying questions when the result is too vague;
4. writes the first `goal.md` version and keeps every later version;
5. requires explicit `approve_goal` / `approve_plan` before the runner or
   scheduler is allowed to touch code.

No model call is required for the deterministic intake path. An optional
analyzer callable (or the DeepSeek planner) can be injected for richer
extraction; the fallback never executes code and never invents a plan.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import uuid
from datetime import datetime
from pathlib import Path

from .settings import DEFAULTS, ROOT, Project

MISSION_FILE = "mission.json"
RAW_FILE = "raw-goal.txt"
VERSIONS_DIR = "versions"
HISTORY_FILE = "mission-history.jsonl"

SUBJECTIVE = (
    "بهتر", "بهینه", "تمیز", "خوب", "زیبا", "مناسب", "سریع", "دقیق",
    "کاربرپسند", "ساده", "کوچک", "مدرن", "کاربردی", "انعطاف‌پذیر",
)
CONSTRAINT_HINTS = (
    "فقط", "بدون", "نباید", "حداکثر", "حداقل", "بودجه", "زمان", "مهلت",
    "کتابخانه", "وابستگی", "آفلاین", "offline", "local", "no external",
    "without", "deadline", "باید تا", "باید حداکثر", "باید حداقل",
    "must not", "must use",
)
ACCEPTANCE_HINTS = ("باید", "می‌خواهم", "انتظار", "معیار", "accept", "must", "should", "تست")
CONTRADICTION_PAIRS = (
    ("بدون تست", "تست کامل"),
    ("بدون تست", "همه تست"),
    ("آفلاین", "api"),
    ("offline", "api"),
    ("سریع", "دقیق"),
    ("همه", "فقط"),
    ("بدون وابستگی", "pip install"),
    ("no external", "pip install"),
)


def _iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _slug(text: str, fallback: str) -> str:
    words = re.findall(r"[A-Za-z][A-Za-z0-9_-]{1,24}", text or "")
    slug = "-".join(words[:3]).lower().strip("-")
    return (slug or fallback)[:40]


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?؟])\s+|\n+|؛", text or "")
    # Markdown headings are document structure, not goal requirements. The
    # clarification answer is appended after a "# پاسخ تکمیلی" heading; keeping
    # that heading as R3 makes the planner cover a sentence the user never
    # stated, and the coverage gate then rejects an otherwise valid plan.
    return [
        part.strip(" \t-•*")
        for part in parts
        if part.strip(" \t-•*") and not part.lstrip().startswith("#")
    ]


def _dedupe(items: list[str]) -> list[str]:
    seen = set()
    out = []
    for item in items:
        key = re.sub(r"\s+", " ", item).strip().lower()
        if key and key not in seen:
            seen.add(key)
            out.append(item.strip())
    return out


def analyze_heuristic(text: str) -> dict:
    text = (text or "").strip()
    sentences = _sentences(text)
    constraints: list[str] = []
    requirements: list[str] = []
    for sentence in sentences:
        clauses = [c.strip() for c in re.split(r"[،,]\s*", sentence) if c.strip()]
        req_clauses = [c for c in clauses if not any(k in c.lower() for k in CONSTRAINT_HINTS)]
        constraints += [c for c in clauses if any(k in c.lower() for k in CONSTRAINT_HINTS)]
        requirements += req_clauses or [sentence]
    acceptance = [s for s in requirements if any(k in s.lower() for k in ACCEPTANCE_HINTS)]
    if not acceptance:
        acceptance = requirements[:3]
    subjective = [s for s in sentences if any(word in s for word in SUBJECTIVE)]
    contradictions = []
    low = text.lower()
    for left, right in CONTRADICTION_PAIRS:
        if left in low and right in low:
            contradictions.append(f"«{left}» با «{right}» ناسازگار به نظر می‌رسد")
    questions = []
    if not requirements:
        questions.append("هدف دقیق و خروجی نهایی چیست؟ (چه چیزی باید تحویل داده شود؟)")
    if not constraints:
        questions.append("چه محدودیت‌هایی دارید؟ (زمان، بودجه، کتابخانه، آفلاین بودن، …)")
    if not acceptance or subjective:
        questions.append("معیار پذیرش قابل اندازه‌گیری چیست؟ (تست/دستور/فایل دقیق)")
    if len(text) < 60:
        questions.append("جزئیات بیشتری بدهید: مخاطب، خروجی، و اولویت اصلی.")
    status = "needs_clarification" if contradictions or questions else "goal_draft"
    return {
        "title": (sentences[0] if sentences else text)[:100],
        "objective": text[:1200],
        "requirements": _dedupe(requirements[:12]),
        "constraints": _dedupe(constraints[:12]),
        "non_goals": [],
        "acceptance": _dedupe(acceptance[:8]),
        "questions": _dedupe(questions),
        "ambiguities": _dedupe(subjective + contradictions),
        "contradictions": _dedupe(contradictions),
        "status": status,
        "method": "heuristic",
    }


def analyze(text: str, analyzer=None, use_llm: bool = False) -> dict:
    if analyzer is not None:
        result = analyzer(text)
        if isinstance(result, dict):
            result.setdefault("method", "custom")
            result.setdefault("status", "goal_draft")
            result.setdefault("questions", [])
            return result
    if use_llm:
        try:
            from . import llm
            from .ollama import _extract_json

            system = (
                "You extract a software project brief from a user's natural-language command. "
                "Return JSON only with keys: title, objective, requirements (array), constraints (array), "
                "non_goals (array), acceptance (array), questions (array), ambiguities (array), "
                "contradictions (array). Use Persian text. Do not invent a plan or code."
            )
            text_out, _usage = llm.chat(system, text, max_tokens=2000)
            parsed = _extract_json(text_out) or {}
            if parsed:
                parsed.setdefault("method", "llm")
                parsed.setdefault("status", "goal_draft")
                for key in ("requirements", "constraints", "acceptance", "questions", "ambiguities", "contradictions"):
                    parsed.setdefault(key, [])
                return parsed
        except Exception:  # noqa: BLE001 - deterministic fallback is intentional
            pass
    return analyze_heuristic(text)


def _project_root(project) -> Path:
    return Path(getattr(project, "root", ROOT))


def mission_path(project) -> Path:
    return Path(project.state_dir) / MISSION_FILE


def load(project) -> dict | None:
    path = mission_path(project)
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def _history(project, event: dict) -> None:
    path = Path(project.state_dir) / HISTORY_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"ts": _iso(), **event}, ensure_ascii=False) + "\n")


def _save(project, mission: dict) -> None:
    path = mission_path(project)
    path.parent.mkdir(parents=True, exist_ok=True)
    mission["updated_at"] = _iso()
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(mission, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def goal_markdown(mission: dict) -> str:
    goal = mission.get("goal") or {}
    lines = [
        f"# هدف: {goal.get('title') or mission.get('id')}",
        "",
        f"> شناسهٔ مأموریت: `{mission.get('id')}`",
        "",
        "## هدف",
        goal.get("objective") or "",
        "",
        "## خواسته‌ها",
    ]
    lines += [f"- R{i + 1}: {item}" for i, item in enumerate(goal.get("requirements") or [])] or ["- (تعیین نشده)"]
    lines += ["", "## محدودیت‌ها"]
    lines += [f"- {item}" for item in goal.get("constraints") or []] or ["- (تعیین نشده)"]
    lines += ["", "## معیار پذیرش"]
    lines += [f"- {item}" for item in goal.get("acceptance") or []] or ["- (تعیین نشده)"]
    if goal.get("non_goals"):
        lines += ["", "## خارج از دامنه"]
        lines += [f"- {item}" for item in goal["non_goals"]]
    if goal.get("questions"):
        lines += ["", "## سؤال‌های تکمیلی"]
        lines += [f"- {item}" for item in goal["questions"]]
    if goal.get("contradictions"):
        lines += ["", "## تناقض‌ها"]
        lines += [f"- {item}" for item in goal["contradictions"]]
    lines += ["", "## دستور خام", "", "```text", mission.get("raw_text") or "", "```", ""]
    return "\n".join(lines)


def _write_goal_version(project, mission: dict) -> dict:
    goal = mission["goal"]
    version = int(mission.get("current_goal_version") or 0) + 1
    text = goal_markdown(mission)
    versions = Path(project.state_dir) / VERSIONS_DIR
    versions.mkdir(parents=True, exist_ok=True)
    path = versions / f"goal-v{version}.md"
    path.write_text(text, encoding="utf-8")
    project.goal_path.write_text(text, encoding="utf-8")
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
    entry = {
        "version": version,
        "path": str(path),
        "created_at": _iso(),
        "sha": digest,
        "approved": False,
    }
    mission.setdefault("goal_versions", []).append(entry)
    mission.setdefault("plan_versions", [])
    mission["current_goal_version"] = version
    mission["current_plan_version"] = 0
    mission["goal_approved"] = False
    mission["plan_approved"] = False
    mission["status"] = (
        "needs_clarification"
        if (goal.get("contradictions") or goal.get("questions") or not goal.get("requirements"))
        else "goal_draft"
    )
    return entry


def _create_project(base: Path, name: str) -> Project:
    target = base / "projects" / name
    if not target.is_dir():
        (target / "workspace").mkdir(parents=True)
        (target / "state").mkdir(parents=True)
        cfg = copy.deepcopy(DEFAULTS)
        cfg["executor"]["mode"] = "dsh"
        cfg["executor"]["adapter"] = "persistent"
        cfg["executor"]["dsh_home"] = str(base / "logs" / "dsh-home" / name)
        cfg["judge"]["enabled"] = True
        cfg["git"]["enabled"] = True
        cfg.setdefault("correction", {})["enabled"] = True
        cfg.setdefault("tests", {})["enabled"] = True
        cfg.setdefault("watch", {})["enabled"] = False
        cfg.setdefault("quality", {})["require_command_check"] = True
        cfg["quality"]["judge_high_confidence_veto"] = True
        (target / "config.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        (target / "goal.md").write_text("# goal\n", encoding="utf-8")
    return Project(name, root=base)


def create(
    text: str,
    project: str = "",
    root: Path | None = None,
    analyzer=None,
    use_llm: bool = False,
) -> dict:
    raw = (text or "").strip()
    if not raw:
        raise ValueError("empty goal text")
    base = Path(root) if root else ROOT
    mission_id = "m-" + datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
    if project and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", project.strip()):
        raise ValueError("project name must match [A-Za-z0-9._-] (max 64)")
    name = project.strip() or _slug(raw, "mission-" + mission_id[-6:])
    proj = _create_project(base, name)
    # A second mission for the same project is allowed; the latest is current.
    mission = {
        "id": mission_id,
        "project": name,
        "raw_text": raw,
        "created_at": _iso(),
        "updated_at": _iso(),
        "status": "draft",
        "goal": {},
        "goal_versions": [],
        "plan_versions": [],
        "current_goal_version": 0,
        "current_plan_version": 0,
        "goal_approved": False,
        "plan_approved": False,
        "approval": {},
    }
    (proj.state_dir / RAW_FILE).write_text(raw, encoding="utf-8")
    mission["goal"] = analyze(raw, analyzer=analyzer, use_llm=use_llm)
    _write_goal_version(proj, mission)
    _save(proj, mission)
    _history(proj, {"event": "created", "mission": mission_id, "project": name, "status": mission["status"]})
    return {"mission": mission, "project": proj, "goal_markdown": goal_markdown(mission)}


def add_answer(
    text: str,
    project: str,
    root: Path | None = None,
    analyzer=None,
    use_llm: bool = False,
) -> dict:
    base = Path(root) if root else ROOT
    proj = Project(project, root=base)
    mission = load(proj)
    if not mission:
        raise ValueError("no mission for this project")
    answer = (text or "").strip()
    if not answer:
        raise ValueError("empty answer")
    mission["raw_text"] = (mission.get("raw_text") or "") + "\n\n# پاسخ تکمیلی\n" + answer
    (proj.state_dir / RAW_FILE).write_text(mission["raw_text"], encoding="utf-8")
    mission["goal"] = analyze(mission["raw_text"], analyzer=analyzer, use_llm=use_llm)
    _write_goal_version(proj, mission)
    _save(proj, mission)
    _history(proj, {"event": "answered", "mission": mission["id"], "version": mission["current_goal_version"]})
    return {"mission": mission, "project": proj}


def approve_goal(project: str, version: int | None = None, root: Path | None = None) -> dict:
    base = Path(root) if root else ROOT
    proj = Project(project, root=base)
    mission = load(proj)
    if not mission:
        raise ValueError("no mission for this project")
    wanted = int(version or mission.get("current_goal_version") or 0)
    if wanted != int(mission.get("current_goal_version") or 0):
        raise ValueError("only the current goal version can be approved")
    entry = next((v for v in mission.get("goal_versions") or [] if int(v.get("version") or 0) == wanted), None)
    if entry is None:
        raise ValueError(f"goal version {wanted} not found")
    entry["approved"] = True
    entry["approved_at"] = _iso()
    mission["goal_approved"] = True
    mission["plan_approved"] = False  # a new goal invalidates the old plan approval
    mission["status"] = "goal_approved"
    mission["approval"]["goal"] = {"version": wanted, "at": _iso()}
    _save(proj, mission)
    _history(proj, {"event": "goal_approved", "mission": mission["id"], "version": wanted})
    return mission


def register_plan(project, plan: dict, root: Path | None = None) -> dict:
    base = Path(root) if root else ROOT
    proj = project if hasattr(project, "state_dir") else Project(str(project), root=base)
    mission = load(proj)
    if not mission:
        return {}
    version = int(mission.get("current_plan_version") or 0) + 1
    version = max([version] + [int(v.get("version") or 0) for v in mission.get("plan_versions") or []])
    versions = Path(proj.state_dir) / VERSIONS_DIR
    versions.mkdir(parents=True, exist_ok=True)
    path = versions / f"plan-v{version}.json"
    payload = dict(plan)
    payload["mission_id"] = mission["id"]
    payload["version"] = version
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    mission.setdefault("plan_versions", []).append({
        "version": version, "path": str(path), "created_at": _iso(), "approved": False,
    })
    mission["current_plan_version"] = version
    mission["plan_approved"] = False
    mission["plan_hash"] = ""
    mission["status"] = "plan_draft"
    _save(proj, mission)
    _history(proj, {"event": "plan_registered", "mission": mission["id"], "version": version})
    return mission


def approve_plan(project: str, version: int | None = None, root: Path | None = None) -> dict:
    base = Path(root) if root else ROOT
    proj = Project(project, root=base)
    mission = load(proj)
    if not mission:
        raise ValueError("no mission for this project")
    if not mission.get("goal_approved"):
        raise ValueError("goal is not approved yet")
    wanted = int(version or mission.get("current_plan_version") or 0)
    if wanted != int(mission.get("current_plan_version") or 0):
        raise ValueError("only the current plan version can be approved")
    entry = next((v for v in mission.get("plan_versions") or [] if int(v.get("version") or 0) == wanted), None)
    if entry is None:
        raise ValueError(f"plan version {wanted} not found")
    entry["approved"] = True
    entry["approved_at"] = _iso()
    entry["plan_hash"] = _plan_hash(proj)
    mission["plan_approved"] = True
    mission["plan_hash"] = entry["plan_hash"]
    mission["status"] = "plan_approved"
    mission["approval"]["plan"] = {"version": wanted, "at": _iso()}
    _save(proj, mission)
    _history(proj, {"event": "plan_approved", "mission": mission["id"], "version": wanted})
    return mission


def _plan_hash(project) -> str:
    import hashlib
    path = Path(project.dir) / "plan.json"
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return ""


def gate(project) -> str:
    """Return a block reason, or '' when execution is allowed.

    Projects without a mission file keep the legacy behavior (hand-written
    goal.md/plan.json). New missions must explicitly approve both Goal and Plan.
    """
    mission = load(project)
    if not mission:
        return ""
    if not mission.get("goal_approved"):
        return "goal not approved: run `python -m supervisor approve --project <name> --goal`"
    if not mission.get("plan_approved"):
        return "plan not approved: run `python -m supervisor approve --project <name> --plan`"
    approved_hash = str(mission.get("plan_hash") or "")
    current_hash = _plan_hash(project)
    if approved_hash != current_hash:
        return "plan changed since approval: re-approve the current plan"
    return ""


def summary(mission: dict) -> dict:
    goal = mission.get("goal") or {}
    return {
        "id": mission.get("id"),
        "project": mission.get("project"),
        "status": mission.get("status"),
        "goal_approved": bool(mission.get("goal_approved")),
        "plan_approved": bool(mission.get("plan_approved")),
        "title": goal.get("title"),
        "requirements": goal.get("requirements") or [],
        "constraints": goal.get("constraints") or [],
        "acceptance": goal.get("acceptance") or [],
        "questions": goal.get("questions") or [],
        "ambiguities": goal.get("ambiguities") or [],
        "contradictions": goal.get("contradictions") or [],
        "goal_version": mission.get("current_goal_version"),
        "plan_version": mission.get("current_plan_version"),
        "goal_versions": len(mission.get("goal_versions") or []),
        "plan_versions": len(mission.get("plan_versions") or []),
    }
