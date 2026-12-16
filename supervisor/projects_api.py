"""Read-only project state API used by the dashboard.

The dashboard must never invent an "active" project from the newest DSH session.
Every project row contains its own `state.json`, its own `dsh_session`, and the
usage decoded from *that* session. Missing data stays `None`/unknown and is
reported as an error; it is never replaced with zero.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from . import dsh_usage, session_binding
from .locks import ProjectLockManager
from .settings import ROOT


def _read_json(path: Path) -> tuple[dict, str]:
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except OSError as exc:
        return {}, f"cannot read {path.name}: {exc}"
    except ValueError as exc:
        return {}, f"invalid JSON in {path.name}: {exc}"
    if not isinstance(value, dict):
        return {}, f"{path.name} is not an object"
    return value, ""


def _age_s(ts: str | None) -> float | None:
    if not ts:
        return None
    try:
        value = datetime.fromisoformat(str(ts))
        return max(0.0, (datetime.now().astimezone() - value.astimezone()).total_seconds())
    except (TypeError, ValueError):
        return None


def _tokens_known(tokens: dict | None) -> bool:
    return isinstance(tokens, dict) and "total" in tokens


def _session_view(project_dir: Path, cfg: dict, state: dict) -> dict:
    binding = session_binding.status_for_dir(project_dir)
    session_id = str(state.get("dsh_session") or binding.get("session_id") or "")
    configured_home = str((cfg.get("executor") or {}).get("dsh_home") or "")
    home = binding.get("dsh_home") or configured_home or None
    usage = dsh_usage.read_usage_ex(session_id, home=home) if session_id else {
        "available": False,
        "error": "project has no dsh_session",
        "session_id": "",
    }
    tokens = usage.get("tokens") if usage.get("available") else None
    cost = None
    if _tokens_known(tokens):
        # local import avoids a module cycle at import time
        from .telemetry import estimate_cost

        cost = estimate_cost(tokens)
    return {
        "id": session_id or None,
        "binding": binding,
        "available": bool(usage.get("available")),
        "path": usage.get("path"),
        "tokens": tokens,
        "cost_usd": cost,
        "method": usage.get("method"),
        "partial": bool(usage.get("partial")),
        "uncertain": bool(usage.get("uncertain")),
        "model": usage.get("model") or "",
        "provider": usage.get("provider") or "",
        "steps": int(usage.get("steps") or 0),
        "tool_calls": int(usage.get("toolCalls") or 0),
        "error": usage.get("error") or "",
        "mtime": usage.get("mtime"),
    }


def project_view(name: str, root: Path | None = None) -> dict:
    base = Path(root) if root else ROOT
    project_dir = base / "projects" / name
    cfg, cfg_error = _read_json(project_dir / "config.json")
    state, state_error = _read_json(project_dir / "state" / "state.json")
    state_missing = bool(
        state_error and not (project_dir / "state" / "state.json").exists()
    )
    if state_missing:
        # No run has been started. Keep this explicit instead of surfacing a
        # raw FileNotFoundError; the phase below comes from the mission.
        state_error = "no execution state yet"
    binding = session_binding.status_for_dir(project_dir)
    if state_error and binding.get("bound"):
        # observer-only projects may not have a runner state yet
        state_error = ""
    errors: list[str] = []
    if cfg_error:
        errors.append(cfg_error)
    if state_error:
        errors.append(state_error)

    steps = state.get("steps") if isinstance(state.get("steps"), dict) else {}
    counts = {"total": len(steps), "passed": 0, "failed": 0, "blocked": 0,
              "pending": 0, "running": 0, "unreviewed": 0}
    step_rows = []
    for sid, step in steps.items():
        if not isinstance(step, dict):
            continue
        status = str(step.get("status") or "pending")
        if status in counts:
            counts[status] += 1
        step_rows.append(
            {
                "id": sid,
                "title": step.get("title") or "",
                "status": status,
                "attempts": int(step.get("attempts") or 0),
                "producer_attempts": int(step.get("producer_attempts") or 0),
                "review_attempts": int(step.get("review_attempts") or 0),
                "verdict": step.get("verdict"),
                "review_pending": bool(step.get("review_pending")),
                "blocked_reason": step.get("blocked_reason") or "",
                "last_attempt": step.get("last_attempt"),
            }
        )

    current_id = state.get("current")
    current_step = next((row for row in step_rows if row["id"] == current_id), None)
    if current_step is None:
        current_step = next((row for row in step_rows if row["status"] != "passed"), None)

    phase = state.get("phase") or ""
    message = state.get("message") or ""
    stale_plan_block = (
        phase == "blocked" and "plan not approved" in message.lower()
    )
    if not phase or stale_plan_block:
        mission = {}
        try:
            from . import intake
            from .settings import Project

            mission = intake.load(Project(name, root=base)) or {}
        except Exception:  # noqa: BLE001 - a missing mission is display state, not a crash
            mission = {}
        if mission.get("plan_approved") and stale_plan_block:
            phase = "plan_approved"
            message = "Plan approved; run has not started"
        elif not phase:
            if mission.get("plan_approved"):
                phase = "plan_approved"
                message = "Plan approved; run has not started"
            elif mission.get("current_plan_version"):
                phase = "plan_draft"
                message = "Plan draft; approval required before run"
            elif mission.get("goal_approved"):
                phase = "goal_approved"
                message = "Goal approved; Plan has not been generated"
            else:
                phase = "not_started"
                message = "No registered Plan or execution state yet"

    events_path = project_dir / "state" / "events.jsonl"
    try:
        event_count = sum(1 for line in events_path.read_text(encoding="utf-8").splitlines() if line.strip())
    except OSError:
        event_count = 0
    evidence_dir = project_dir / "state" / "evidence"
    evidence_attempts = sum(1 for path in evidence_dir.glob("*/*") if path.is_dir()) if evidence_dir.is_dir() else 0
    queue_pending = 0
    try:
        import sqlite3
        queue_db = base / "logs" / "agent-queue.sqlite"
        if queue_db.is_file():
            conn = sqlite3.connect(f"file:{queue_db}?mode=ro", uri=True)
            try:
                queue_pending = int(conn.execute(
                    "SELECT COUNT(*) FROM messages WHERE session_id=? AND status IN ('pending','sent')",
                    (str(state.get("dsh_session") or ""),),
                ).fetchone()[0])
            finally:
                conn.close()
    except Exception:  # noqa: BLE001 - dashboard must remain read-only/best-effort
        queue_pending = 0
    needs_human = any(
        row["status"] == "blocked"
        and "human" in str(row.get("blocked_reason") or "").lower()
        for row in step_rows
    )

    config_executor = cfg.get("executor") or {}
    config_judge = cfg.get("judge") or {}
    last_attempt = (current_step or {}).get("last_attempt")

    stats = state.get("stats") or {}
    state_token_source = str(stats.get("token_source") or "")
    if not state_token_source:
        state_token_source = "legacy-unverified" if int(stats.get("total_tokens") or 0) else "unknown"
    state_tokens = {
        "input": int(stats.get("input_tokens") or 0),
        "output": int(stats.get("output_tokens") or 0),
        "cache_read": int(stats.get("cache_tokens") or 0),
        "cache_write": 0,
        "total": int(stats.get("total_tokens") or 0),
        "source": state_token_source,
        "known": state_token_source in {
            "dsh-session-incremental", "dsh-session-cumulative", "measured", "rebuilt",
        },
    }
    if not any(state_tokens[key] for key in ("input", "output", "cache_read", "total")):
        state_tokens = None

    session = _session_view(project_dir, cfg, state)
    if not session["available"] and session.get("error") and state.get("dsh_session"):
        errors.append("session: " + str(session["error"])[:220])

    lock_manager = ProjectLockManager(root=base)
    holder = lock_manager.holder(project_dir)
    busy_state = state.get("busy") if isinstance(state.get("busy"), dict) else None
    busy = bool((holder and holder.get("alive")) or busy_state)
    owner = holder if holder and holder.get("alive") else busy_state

    last_judge = state.get("last_judge") if isinstance(state.get("last_judge"), dict) else None
    judge_age = _age_s((last_judge or {}).get("ts"))
    if not config_judge.get("enabled", True):
        judge_status = "disabled"
    elif not last_judge:
        judge_status = "never"
    elif str(last_judge.get("verdict")) == "error":
        judge_status = "error"
    elif judge_age is not None and judge_age > 600:
        judge_status = "idle"
    else:
        judge_status = "ok"

    producer_status = "idle"
    if busy and current_step:
        producer_status = "running"
    elif current_step and current_step["status"] in {"failed", "blocked"}:
        producer_status = current_step["status"]
    elif current_step and current_step["status"] == "unreviewed":
        producer_status = "waiting_review"

    step_status = (current_step or {}).get("status")
    if step_status in {"failed", "blocked"} and not (current_step or {}).get("blocked_reason"):
        errors.append("blocked/failed step has no reason recorded")
    if session["available"] and state_tokens:
        delta = int((session.get("tokens") or {}).get("total") or 0) - int(state_tokens.get("total") or 0)
        if delta:
            errors.append(
                f"token mismatch: session={int((session.get('tokens') or {}).get('total') or 0)} "
                f"state={int(state_tokens.get('total') or 0)} delta={delta}"
            )

    return {
        "id": name,
        "name": name,
        "phase": phase,
        "message": message,
        "enabled": bool(cfg.get("enabled", True)),
        "updated_at": state.get("updated_at"),
        "finished_at": state.get("finished_at"),
        "last_updated_age_s": _age_s(state.get("updated_at")),
        "busy": busy,
        "owner": owner,
        "steps": counts,
        "current_step": current_step,
        "step_rows": step_rows[:40],
        "producer": {
            "status": producer_status,
            "current_step": (current_step or {}).get("id"),
            "attempts": int((current_step or {}).get("attempts") or 0),
            "producer_attempts": int((current_step or {}).get("producer_attempts") or 0),
            "review_attempts": int((current_step or {}).get("review_attempts") or 0),
            "review_pending": bool((current_step or {}).get("review_pending")),
            "last_attempt": last_attempt if isinstance(last_attempt, dict) else None,
            "executor_mode": config_executor.get("mode"),
        },
        "control": {
            "events": event_count,
            "evidence_attempts": evidence_attempts,
            "needs_human": needs_human,
            "queue_pending": queue_pending,
        },
        "judge": {
            "enabled": bool(config_judge.get("enabled", True)),
            "model": config_judge.get("model"),
            "status": judge_status,
            "last": last_judge,
            "age_s": judge_age,
        },
        "session": session,
        "session_binding": session.get("binding") or {},
        "correction_suggestion": session_binding.correction_suggestion_for_dir(project_dir),
        "session_checks": _read_json(project_dir / "state" / "session-checks.json")[0],
        "state_tokens": state_tokens,
        "state_token_source": state_token_source,
        "token_delta": (
            int((session.get("tokens") or {}).get("total") or 0) - int((state_tokens or {}).get("total") or 0)
            if session["available"] and state_tokens else None
        ),
        "errors": errors,
        "workspace": str(project_dir / "workspace"),
    }


def payload(root: Path | None = None) -> dict:
    base = Path(root) if root else ROOT
    projects = []
    errors = []
    if base.is_dir():
        names = sorted(
            p.name for p in (base / "projects").iterdir()
            if p.is_dir() and (p / "config.json").is_file()
        ) if (base / "projects").is_dir() else []
    else:
        names = []
    for name in names:
        try:
            projects.append(project_view(name, root=base))
        except Exception as exc:  # noqa: BLE001 - one broken project must not hide others
            errors.append(f"{name}: {exc}")
    projects.sort(key=lambda item: (not item.get("busy"), item.get("name") or ""))
    return {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "projects": projects,
        "errors": errors,
    }


def get_project(name: str, root: Path | None = None) -> dict | None:
    if not name:
        return None
    base = Path(root) if root else ROOT
    if not (base / "projects" / name / "config.json").is_file():
        return None
    return project_view(name, root=base)
