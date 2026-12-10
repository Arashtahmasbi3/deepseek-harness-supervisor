"""One-off usage/state reconciliation (Phase 2).

What it does:
  1. backs up the SQLite telemetry database before touching it;
  2. lets `history.History` migrate the schema (old rows become
     `legacy-unverified`, never silently trusted);
  3. recomputes each project's token stats from its own DSH session, keeping the
     previous stats under `stats_legacy_tokens`;
  4. writes a JSON + Markdown diff report under `logs/`.

It never replaces an unknown value with zero. A project without a linked
session is marked `token_source: "unknown"` and keeps its old numbers unchanged.
"""

from __future__ import annotations

import json
import shutil
import time
from datetime import datetime
from pathlib import Path

from . import dsh_usage, projects_api
from .history import History
from .settings import ROOT

STAMP = datetime.now().strftime("%Y%m%d-%H%M%S")


def _stamp() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def _backup_file(path: Path, label: str) -> str:
    if not path.is_file():
        return ""
    target = path.with_name(f"{path.name}.bak-{label}-{_stamp()}")
    try:
        shutil.copy2(path, target)
        return str(target)
    except OSError:
        return ""


def _atomic_json(path: Path, value: dict) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _project_row(name: str, root: Path, apply: bool) -> dict:
    project_dir = root / "projects" / name
    state_path = project_dir / "state" / "state.json"
    try:
        state = json.loads(state_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {"project": name, "status": "error", "error": f"state unreadable: {exc}"}
    try:
        view = projects_api.project_view(name, root=root)
    except Exception as exc:  # noqa: BLE001
        return {"project": name, "status": "error", "error": str(exc)}
    session = view.get("session") or {}
    stats = state.get("stats") if isinstance(state.get("stats"), dict) else {}
    old_total = int(stats.get("total_tokens") or 0)
    row = {
        "project": name,
        "status": "ok",
        "session_id": (session.get("id") or ""),
        "session_available": bool(session.get("available")),
        "session_error": session.get("error") or "",
        "old_state_total_tokens": old_total,
        "new_session_total_tokens": (
            int((session.get("tokens") or {}).get("total") or 0) if session.get("available") else None
        ),
        "delta_total_tokens": (
            int((session.get("tokens") or {}).get("total") or 0) - old_total
            if session.get("available") else None
        ),
        "method": session.get("method"),
        "partial": bool(session.get("partial")),
        "state_backup": "",
    }
    if not session.get("available"):
        # Preserve old stats but explicitly mark them unknown; do not zero.
        if not stats.get("token_source"):
            stats["token_source"] = "unknown"
            if apply:
                try:
                    _atomic_json(state_path, state)
                except OSError:
                    pass
        row["status"] = "unknown-token-source"
        return row

    tokens = session.get("tokens") or {}
    backup = _backup_file(state_path, "usage") if apply else ""
    row["state_backup"] = backup
    stats.setdefault("stats_legacy_tokens", {
        "input_tokens": int(stats.get("input_tokens") or 0),
        "output_tokens": int(stats.get("output_tokens") or 0),
        "cache_tokens": int(stats.get("cache_tokens") or 0),
        "total_tokens": old_total,
        "source": "pre-rebuild",
    })
    stats["input_tokens"] = int(tokens.get("input") or 0)
    stats["output_tokens"] = int(tokens.get("output") or 0)
    stats["cache_tokens"] = int(tokens.get("cache_read") or 0)
    stats["total_tokens"] = int(tokens.get("total") or 0)
    stats["token_source"] = "dsh-session-incremental"
    stats["token_uncertain"] = bool(session.get("partial"))
    stats["tokens_rebuilt_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    if apply:
        try:
            _atomic_json(state_path, state)
        except OSError as exc:
            row["status"] = "state-write-failed"
            row["error"] = str(exc)
            return row
    return row


def run(root: Path | None = None, db_path: Path | None = None, apply: bool = False) -> dict:
    base = Path(root) if root else ROOT
    db = Path(db_path) if db_path else base / "logs" / "telemetry.sqlite"
    db_backup = _backup_file(db, "usage-rebuild") if db.is_file() else ""
    history = History(db)
    migration_backup = history.migration_backup or history.get_meta("migration_backup")
    history.set_meta("usage_rebuilt_at", datetime.now().astimezone().isoformat(timespec="seconds"))
    history.set_meta("usage_rebuild_version", "3")
    history.set_meta("usage_rebuild_backup", db_backup)
    history.set_meta("usage_migration_backup", migration_backup)

    names = sorted(
        p.name for p in (base / "projects").iterdir()
        if p.is_dir() and (p / "config.json").is_file()
    ) if (base / "projects").is_dir() else []
    rows = [_project_row(name, base, apply) for name in names]
    history.close()

    report = {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "applied": bool(apply),
        "db": str(db),
        "db_backup": db_backup,
        "migration_backup": migration_backup,
        "db_schema_version": "3",
        "projects": rows,
        "summary": {
            "projects": len(rows),
            "rebuilt": sum(1 for row in rows if row.get("status") == "ok"),
            "unknown": sum(1 for row in rows if row.get("status") == "unknown-token-source"),
            "errors": sum(1 for row in rows if row.get("status") == "error"),
            "old_total_tokens": sum(int(row.get("old_state_total_tokens") or 0) for row in rows),
            "new_total_tokens": sum(int(row.get("new_session_total_tokens") or 0) for row in rows
                                    if row.get("new_session_total_tokens") is not None),
        },
    }
    logs = base / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    stamp = _stamp()
    json_path = logs / f"usage-rebuild-{stamp}.json"
    md_path = logs / f"usage-rebuild-{stamp}.md"
    _atomic_json(json_path, report)
    lines = [
        "# گزارش بازسازی مصرف (Phase 2)",
        "",
        f"- زمان: {report['generated_at']}",
        f"- اعمال: {report['applied']}",
        f"- DB: `{report['db']}`",
        f"- بکاپ DB: `{report['db_backup'] or '—'}`",
        "",
        "| پروژه | وضعیت | قدیمی | جدید | اختلاف | Session |",
        "|---|---|---:|---:|---:|---|",
    ]
    for row in rows:
        lines.append(
            f"| {row.get('project')} | {row.get('status')} | {row.get('old_state_total_tokens', 0)} | "
            f"{row.get('new_session_total_tokens', '—')} | {row.get('delta_total_tokens', '—')} | "
            f"{row.get('session_id') or '—'} |"
        )
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    report["json_report"] = str(json_path)
    report["md_report"] = str(md_path)
    return report
