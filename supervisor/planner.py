"""Goal decomposition: goal -> phases -> steps -> machine checks -> aspect coverage.

Division of labour, on purpose:
  * DeepSeek (the executor) writes the decomposition; an 8B planner produced vague,
    unmeasurable plans in our tests.
  * Ollama only *audits* the draft (measurable? too big? aspect missing?) and says
    pass/fail with gaps. It never invents steps.
  * The coverage gate is plain code: an aspect is covered or explicitly waived,
    otherwise the plan is refused.
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

from . import executor
from .ollama import Judge

ASPECTS = {
    "functional": "کارکرد اصلی",
    "tests": "تست خودکار",
    "security": "امنیت",
    "quality": "سلامت کد",
    "data": "داده و خطا",
    "docs": "مستندات و اجرا",
    "ops": "پیکربندی و عملیات",
    "performance": "کارایی",
}

CHECK_TYPES = {"file_exists", "file_contains", "command", "git_scope"}

PLANNER_SYSTEM = """You are a senior software architect. You decompose ONE project goal into
a small phased plan for an autonomous coding agent that works in turns.

Hard rules:
1. Exactly 3 phases, and exactly 3 steps per phase (9 steps max).
2. Do NOT call any tool. Do not read files. Do not run commands. Answer directly.
3. Do not plan "inspect the environment" or "check the version" steps: start from real work.
4. Every step needs: title, instruction (concrete, imperative, no options), acceptance
   (max 2 measurable statements, one line each), checks (machine-verifiable), aspects,
   file_scope (workspace-relative paths), required_tests, risk (low|medium|high),
   parallelizable (bool), covers (goal requirement ids like R1), estimate
   ({"minutes":N,"tokens":N}).
5. Prefer a runnable command as the truth of a step:
   {"type":"file_exists","path":"x.py"}
   {"type":"file_contains","path":"x.py","pattern":"def foo"}
   {"type":"command","run":"{PY} -m unittest discover -q"}
   Use {PY} for the python executable in commands.
5b. Every step that produces code MUST include at least one "command" check that
    actually runs something. file_exists/file_contains alone are not enough.
5c. Any Python check that reads a file or prints Persian MUST pass
    encoding='utf-8' (Windows default code page breaks Persian text).
5d. A command check MUST be one argv-style command. Never use shell
    chaining or redirection (&&, ;, |, >, <, newlines). If a step needs
    several commands, emit several independent command checks instead.
6. Cover every aspect at least once across the plan, or waive it explicitly with a reason.
7. Cover every goal requirement (R1, R2, …) in at least one step's `covers`; do not invent
   requirements that are not in the goal.
8. Forbidden in acceptance text: "clean", "better", "nice", "appropriate", "optimized".
9. Field names are exactly: phases, steps, instruction, acceptance, checks, aspects,
   file_scope, required_tests, risk, parallelizable, covers, estimate.
10. Be terse. instruction <= 220 characters (one or two sentences, no lists inside).
   Each acceptance item <= 90 characters, at most 2 per step. phase outcome <= 120 chars.
11. Output one JSON object only. No markdown fences, no commentary, no second object.
"""

CRITIC_SYSTEM = """You audit a software project plan. You do NOT rewrite it and you do NOT add
requirements. You only report defects, in Persian, at most 5.

Look for exactly these defects:
1. Acceptance criteria that cannot be measured or executed.
2. A step too large for one agent turn (multiple deliverables in one instruction).
3. An aspect from the list that no step covers and that is not waived with a reason.
4. A step with no machine check, or with a check that does not really test the work.
5. An instruction that is vague, optional, or offers choices.
6. Security mistakes: secrets in code, secrets committed, wildcard permissions.

Answer JSON only: {"ok": true|false, "gaps": ["..."]}.
Set ok=false whenever you list a gap.
"""

REVIEW_SCHEMA = {
    "type": "object",
    "properties": {
        "ok": {"type": "boolean"},
        "gaps": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["ok", "gaps"],
}


# ---------------------------------------------------------------- normalisation
def _split_command_sequence(text: str) -> list[str]:
    """Split top-level ``&&``, ``;`` and newlines into independent commands.

    Quoted text is kept intact. Pipes and redirection are deliberately not
    interpreted here: they change command semantics and are rejected by the
    Plan validator instead of being silently rewritten.
    """
    parts: list[str] = []
    buf: list[str] = []
    quote = ""
    index = 0
    while index < len(text):
        char = text[index]
        nxt = text[index + 1] if index + 1 < len(text) else ""
        if quote:
            buf.append(char)
            if char == quote:
                if quote == '"' and nxt == '"':
                    buf.append(nxt)
                    index += 2
                    continue
                quote = ""
            index += 1
            continue
        if char in {"'", '"'}:
            quote = char
            buf.append(char)
            index += 1
            continue
        if char == "&" and nxt == "&":
            segment = "".join(buf).strip()
            if segment:
                parts.append(segment)
            buf = []
            index += 2
            continue
        if char == ";" or char in "\r\n":
            segment = "".join(buf).strip()
            if segment:
                parts.append(segment)
            buf = []
            index += 1
            continue
        buf.append(char)
        index += 1
    segment = "".join(buf).strip()
    if segment:
        parts.append(segment)
    return parts


def _expand_check(check: dict) -> list[dict]:
    if check.get("type") != "command":
        return [check]
    parts = _split_command_sequence(str(check.get("run") or ""))
    if len(parts) <= 1:
        return [check]
    expanded: list[dict] = []
    for index, part in enumerate(parts, 1):
        item = dict(check)
        item["run"] = part
        if check.get("name"):
            item["name"] = f"{check['name']} [{index}]"
        expanded.append(item)
    return expanded


def _clean_check(raw: dict) -> dict | None:
    kind = raw.get("type")
    if kind not in CHECK_TYPES:
        return None
    if kind in {"file_exists", "file_contains"} and not raw.get("path"):
        return None
    if kind == "file_contains" and not raw.get("pattern"):
        return None
    if kind == "command" and not raw.get("run"):
        return None
    if kind == "git_scope" and not raw.get("allow"):
        return None
    out = {"type": kind}
    for key in ("name", "path", "pattern", "run", "allow", "expect_exit"):
        if key in raw:
            out[key] = raw[key]
    return out


def _checks_from(step: dict) -> list[dict]:
    """Accept `checks`, and tolerate `verification` written as plain commands."""
    checks = [
        _expand_check(check)
        for check in (_clean_check(c) for c in (step.get("checks") or []) if isinstance(c, dict))
        if check
    ]
    flat = [item for group in checks for item in group]
    if flat:
        return flat
    for item in step.get("verification") or []:
        if isinstance(item, dict):
            check = _clean_check(item)
            if check:
                flat.extend(_expand_check(check))
        elif isinstance(item, str) and item.strip():
            flat.extend(
                _expand_check({"type": "command", "run": item.strip(), "expect_exit": 0})
            )
    return flat


def _as_list(value) -> list[str]:
    """Acceptance may arrive as a list, a string, or numbered lines."""
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    if not isinstance(value, str):
        return []
    lines = [line.strip(" \t-•*") for line in value.splitlines() if line.strip()]
    cleaned = []
    for line in lines:
        for prefix in ("۱)", "۲)", "۳)", "۴)", "۵)", "1)", "2)", "3)", "4)", "5)"):
            if line.startswith(prefix):
                line = line[len(prefix):].strip()
        cleaned.append(line)
    return [item for item in cleaned if item]


def normalise(payload: dict) -> dict:
    phases_in = payload.get("phases")
    if not phases_in and isinstance(payload.get("steps"), list):
        # tolerate a flat plan: wrap it into a single phase
        phases_in = [{"id": "p1", "title": "فاز ۱", "steps": payload["steps"]}]
    phases_out: list[dict] = []
    for phase_index, phase in enumerate((phases_in or [])[:3]):
        if not isinstance(phase, dict):
            continue
        phase_id = f"p{phase_index + 1}"
        steps_in = phase.get("steps") or phase.get("tasks") or phase.get("subgoals") or []
        steps_out: list[dict] = []
        for step_index, step in enumerate(steps_in[:4]):
            if not isinstance(step, dict):
                continue
            instruction = str(
                step.get("instruction") or step.get("instructions") or step.get("description") or ""
            ).strip()
            title = str(step.get("title") or step.get("name") or "").strip() or instruction[:50]
            acceptance = _as_list(step.get("acceptance") or step.get("acceptance_criteria"))
            if not instruction or not acceptance:
                continue
            aspects = [a for a in (step.get("aspects") or []) if a in ASPECTS] or ["functional"]
            checks = _checks_from(step)
            steps_out.append(
                {
                    "id": f"{phase_id}-{step_index + 1}",
                    "title": title[:110],
                    "instruction": instruction,
                    "acceptance": acceptance[:5],
                    "aspects": aspects,
                    "checks": checks[:6],
                    "command": str(step.get("command") or ""),
                    "depends_on": [
                        str(dep) for dep in (step.get("depends_on") or step.get("depends") or [])
                    ],
                    "file_scope": [str(x) for x in (step.get("file_scope") or [])],
                    "required_tests": [str(x) for x in (step.get("required_tests") or step.get("tests") or [])],
                    "risk": str(step.get("risk") or "medium"),
                    "parallelizable": bool(step.get("parallelizable", True)),
                    "covers": [str(x) for x in (step.get("covers") or [])],
                    "estimate": dict(step.get("estimate") or {}),
                }
            )
        if not steps_out:
            continue
        phases_out.append(
            {
                "id": phase_id,
                "title": str(phase.get("title") or f"فاز {phase_index + 1}")[:110],
                "outcome": str(phase.get("outcome") or "").strip(),
                "steps": steps_out,
            }
        )
    waived = {}
    for item in payload.get("waived") or []:
        if isinstance(item, dict) and item.get("aspect") in ASPECTS:
            waived[str(item["aspect"])] = str(item.get("reason") or "").strip()
    return {"phases": phases_out, "waived": waived}


def flatten(plan: dict) -> list[dict]:
    out: list[dict] = []
    for phase in plan.get("phases") or []:
        for step in phase.get("steps") or []:
            merged = dict(step)
            merged["phase"] = phase["id"]
            out.append(merged)
    return out


# ---------------------------------------------------------------- coverage gate
def coverage(plan: dict) -> dict:
    covered: dict[str, list[str]] = {aspect: [] for aspect in ASPECTS}
    unchecked: list[str] = []
    for step in flatten(plan):
        for aspect in step.get("aspects") or []:
            if aspect in covered:
                covered[aspect].append(step["id"])
        if not step.get("checks"):
            unchecked.append(step["id"])
    waived = plan.get("waived") or {}
    missing = [
        aspect
        for aspect, steps in covered.items()
        if not steps and aspect not in waived
    ]
    return {
        "covered": covered,
        "waived": waived,
        "missing": missing,
        "steps_without_checks": unchecked,
        "steps": len(flatten(plan)),
        "phases": len(plan.get("phases") or []),
    }


def coverage_ok(plan: dict) -> bool:
    report = coverage(plan)
    return not report["missing"] and not report["steps_without_checks"]


def render_plan(plan: dict) -> str:
    """Compact text form handed to the critic (keeps the prompt small)."""
    lines = []
    for phase in plan.get("phases") or []:
        lines.append(f"PHASE {phase['id']}: {phase['title']} — outcome: {phase.get('outcome', '')}")
        for step in phase.get("steps") or []:
            lines.append(f"  STEP {step['id']}: {step['title']}")
            lines.append(f"    instruction: {step['instruction'][:300]}")
            lines.append("    acceptance: " + " | ".join(step.get("acceptance") or []))
            lines.append("    aspects: " + ", ".join(step.get("aspects") or []))
            checks = step.get("checks") or []
            lines.append(
                "    checks: "
                + ("; ".join(f"{c.get('type')}({c.get('path') or c.get('run') or ''})" for c in checks) or "NONE")
            )
    if plan.get("waived"):
        lines.append("WAIVED: " + ", ".join(f"{k} ({v})" for k, v in plan["waived"].items()))
    return "\n".join(lines)


# ---------------------------------------------------------------- LLM calls
def draft(project, log=print, from_raw: bool = False) -> dict:
    goal = project.goal_text()
    if not goal:
        raise SystemExit("goal.md is empty; write the project goal first")
    from . import llm
    from .docs import master_prompt

    dump = project.state_dir / "planner-raw.txt"
    if from_raw and dump.is_file():
        from .ollama import _extract_json

        payload = _extract_json(dump.read_text(encoding="utf-8"))
        if not payload:
            raise SystemExit("planner-raw.txt is not parsable JSON")
        plan = normalise(payload)
        if not plan["phases"]:
            raise SystemExit("planner-raw.txt produced no usable phases")
        return plan

    task = "\n".join(
        [
            "TASK: decompose the project goal below into a 3-phase plan.",
            "",
            "GOAL:",
            goal,
            "",
            "PROJECT RULES (master prompt):",
            master_prompt(project)[:1200] or "(none)",
            "",
            "ASPECTS (use these exact keys): " + ", ".join(f"{k}={v}" for k, v in ASPECTS.items()),
            "",
            "OUTPUT SHAPE (JSON only):",
            '{"phases":[{"title":"...","outcome":"...","steps":[{"title":"...",'
            '"instruction":"...","acceptance":["..."],"aspects":["functional"],'
            '"checks":[{"type":"command","run":"{PY} -m unittest discover -q"}],'
            '"file_scope":["src/app.py"],"required_tests":["unit"],"risk":"medium",'
            '"parallelizable":true,"covers":["R1"],"estimate":{"minutes":10,"tokens":1500}}]}],'
            '"waived":[{"aspect":"performance","reason":"..."}]}',
            "",
            "Remember: 3 phases, 3 steps each, Persian text, JSON only.",
        ]
    )
    try:
        text, usage = llm.chat(PLANNER_SYSTEM, task, max_tokens=12000)
        if usage.get("finish") == "length":
            # The plan was cut mid-JSON; ask again with an explicit size limit.
            text, usage = llm.chat(
                PLANNER_SYSTEM,
                task
                + "\n\nIMPORTANT: the previous answer was truncated. Produce at most"
                " 2 phases, 2 steps each, instruction <= 120 chars, one check per step.",
                max_tokens=12000,
            )
    except llm.LLMError as exc:
        raise SystemExit(f"planner call failed: {exc}")
    dump.parent.mkdir(parents=True, exist_ok=True)
    dump.write_text(text, encoding="utf-8")
    log(
        f"    planner tokens: {usage.get('input', 0):,} in / {usage.get('output', 0):,} out"
    )
    from .ollama import _extract_json

    payload = _extract_json(text)
    if not payload:
        raise SystemExit("planner returned no parsable JSON:\n" + text[-1200:])
    plan = normalise(payload)
    if not plan["phases"]:
        raise SystemExit("planner produced no usable phases")
    return plan


def critique(project, plan: dict, judge: Judge | None = None) -> list[str] | None:
    judge = judge or Judge(project.section("judge"))
    user = "\n".join(
        [
            f"PROJECT GOAL:\n{project.goal_text()[:800]}",
            "",
            f"ASPECTS: {', '.join(ASPECTS)}",
            "",
            "PLAN:",
            render_plan(plan)[:4000],
        ]
    )
    reply = judge.ask(CRITIC_SYSTEM, user, REVIEW_SCHEMA, num_predict=400)
    if "error" in reply:
        return None
    gaps = [str(g).strip() for g in (reply.get("gaps") or []) if str(g).strip()]
    return gaps[:5]


def revise(project, plan: dict, gaps: list[str]) -> dict:
    from . import llm

    task = "\n".join(
        [
            "This project plan was rejected by an auditor. Fix every gap and return the FULL",
            "corrected plan in the same JSON shape. Do not add unrelated features.",
            "",
            f"GOAL:\n{project.goal_text()[:800]}",
            "",
            "AUDITOR GAPS:",
            "\n".join(f"- {g}" for g in gaps),
            "",
            "CURRENT PLAN JSON:",
            json.dumps(plan, ensure_ascii=False)[:7000],
            "",
            "Rules reminder: 3 phases, 3 steps each, measurable acceptance only, machine checks",
            "on every step, cover or waive every aspect. JSON only.",
        ]
    )
    try:
        text, _usage = llm.chat(PLANNER_SYSTEM, task, max_tokens=8000)
    except llm.LLMError:
        return plan
    from .ollama import _extract_json

    payload = _extract_json(text)
    if not payload:
        return plan
    revised = normalise(payload)
    return revised if revised["phases"] else plan


# ---------------------------------------------------------------- persistence
def write_plan(project, plan: dict, unreviewed: bool = False) -> Path:
    """Validate and atomically replace plan.json.

    The old file is never truncated in place: a temp file is written, the old
    plan is backed up, and only then is the temp file atomically replaced.
    """
    from .plan import PlanInvalid, Step, validate as validate_plan

    steps = []
    for step in flatten(plan):
        steps.append(
            {
                "id": step["id"],
                "title": step["title"],
                "instruction": step["instruction"],
                "acceptance": step["acceptance"],
                "checks": step["checks"],
                "command": step.get("command") or "",
                "aspects": step.get("aspects") or [],
                "phase": step.get("phase"),
                "depends_on": step.get("depends_on") or [],
                "file_scope": step.get("file_scope") or [],
                "required_tests": step.get("required_tests") or [],
                "risk": step.get("risk") or "medium",
                "parallelizable": bool(step.get("parallelizable", True)),
                "covers": step.get("covers") or [],
                "estimate": step.get("estimate") or {},
                "notes": "generated",
            }
        )
    step_objects = [Step.from_dict(item, index) for index, item in enumerate(steps)]
    errors = validate_plan(project, step_objects)
    if errors:
        raise PlanInvalid(errors)

    from . import intake
    mission = intake.load(project)
    flat = flatten(plan)
    estimate_minutes = sum(float((s.get("estimate") or {}).get("minutes") or 10) for s in flat)
    estimate_tokens = sum(float((s.get("estimate") or {}).get("tokens") or 0) for s in flat)
    payload = {
        "goal": project.goal_text()[:400],
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "unreviewed": bool(unreviewed),
        "phases": plan.get("phases") or [],
        "waived": plan.get("waived") or {},
        "mission_id": (mission or {}).get("id"),
        "constraints": ((mission or {}).get("goal") or {}).get("constraints") or [],
        "budget": {"minutes": round(estimate_minutes, 1), "tokens": int(estimate_tokens)},
        "parallel_groups": [
            [s["id"] for s in flat if not (s.get("depends_on") or []) and s.get("parallelizable", True)]
        ],
        "steps": steps,
    }
    target: Path = project.plan_path
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    tmp.write_text(text, encoding="utf-8")
    if target.is_file():
        backup = target.with_suffix(".prev.json")
        try:
            backup.write_text(target.read_text(encoding="utf-8"), encoding="utf-8")
        except OSError:
            pass
    os.replace(tmp, target)
    from . import acceptance
    acceptance.AcceptanceStore(project).sync(steps)
    return target


def _assert_writable(plan: dict, report: dict, project=None) -> None:
    from .plan import PlanInvalid

    errors: list[str] = []
    if not plan.get("phases"):
        errors.append("plan has no phases")
    if report.get("steps_without_checks"):
        errors.append("steps without machine checks: " + ", ".join(report["steps_without_checks"]))
    if report.get("missing"):
        errors.append("uncovered aspects: " + ", ".join(report["missing"]))
    if not report.get("steps"):
        errors.append("plan has no steps")

    if project is not None:
        from . import intake

        mission = intake.load(project)
        if mission:
            goal = mission.get("goal") or {}
            requirements = goal.get("requirements") or []
            steps = flatten(plan)
            for index, requirement in enumerate(requirements, start=1):
                req_id = f"R{index}"
                covered = any(
                    req_id in (step.get("covers") or [])
                    or requirement[:40].lower() in (step.get("instruction") or "").lower()
                    for step in steps
                )
                if not covered:
                    errors.append(f"goal requirement {req_id} is not covered by any step: {requirement[:80]}")
            constraints_text = " ".join(goal.get("constraints") or []).lower()
            hostile = ("pip install", "pip3 install", "npm install", "curl ", "wget ")
            if any(token in constraints_text for token in ("بدون", "no external", "offline", "آفلاین")):
                for step in steps:
                    commands = " ".join(
                        str(c.get("run") or "") for c in (step.get("checks") or [])
                        if c.get("type") == "command"
                    ).lower()
                    if any(token in commands for token in hostile):
                        errors.append(f"step {step.get('id')}: command conflicts with offline/no-dependency constraint")
            mission_id = mission.get("id")
            plan["mission_id"] = mission_id
    if errors:
        raise PlanInvalid(errors)


def build(project, rounds: int = 2, log=print, from_raw: bool = False) -> dict:
    log("  drafting plan with DeepSeek ...")
    plan = draft(project, log=log, from_raw=from_raw)
    if not project.section("judge").get("enabled", True):
        log("  judge disabled — plan will be saved UNREVIEWED")
        report = coverage(plan)
        _assert_writable(plan, report, project=project)
        write_plan(project, plan, unreviewed=True)
        return {"plan": plan, "coverage": report, "unreviewed": True}
    unreviewed = False
    for attempt in range(1, rounds + 1):
        gaps = critique(project, plan)
        if gaps is None:
            log(f"  auditor unavailable (round {attempt}) — plan will be saved UNREVIEWED")
            unreviewed = True
            break
        if not gaps:
            log(f"  auditor: no gaps (round {attempt})")
            break
        log(f"  auditor found {len(gaps)} gap(s) (round {attempt}); revising ...")
        for gap in gaps:
            log(f"    - {gap}")
        plan = revise(project, plan, gaps)
    report = coverage(plan)
    _assert_writable(plan, report, project=project)
    write_plan(project, plan, unreviewed=unreviewed)
    return {"plan": plan, "coverage": report, "unreviewed": unreviewed}
