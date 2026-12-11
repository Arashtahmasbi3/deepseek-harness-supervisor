"""Import the desktop session transcript into a chat project.

The desktop session cannot be *resumed* by the one-shot runner (agent preset
"standard"), but its log is readable: it is a multi-frame zstd file we decode
frame by frame, then extract real user/assistant text.

Result: the chat app shows the full history and the assistant gets a `history.md`
it can read with its own tools when it needs an earlier decision.

FRAGILITY NOTE: this parses the desktop app's private session log format
(multi-frame zstd + event JSON). A DeepSeek Harness update can change that format
and break this importer. Callers (sync/sync-all) already tolerate the failure by
logging "FAILED" and skipping the project; a broken importer never blocks the
rest of the supervisor.
"""

from __future__ import annotations

from . import security

import json
import os
import re
import subprocess
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NODE_SCRIPT = Path(__file__).resolve().parent / "zstd_dump.js"
REMINDER_RE = re.compile(r"<system-reminder>.*?</system-reminder>", re.S)
RUNTIME_RE = re.compile(
    r"^\s*(Time sampled while preparing turn|Browser time zone for this request|"
    r"Elapsed since the preceding).*$",
    re.M,
)


def find_session(session_id: str, home: Path | None = None) -> Path:
    base = (home or Path(os.environ.get("DSH_HOME") or (Path.home() / ".dsh"))) / "sessions"
    if not base.is_dir():
        raise SystemExit(f"no sessions dir: {base}")
    for candidate in base.glob(f"*/{session_id}"):
        if candidate.is_dir():
            return candidate
    raise SystemExit(f"session not found: {session_id} under {base}")


def _node_executable() -> str:
    """Find something that can run zstd_dump.js.

    The sync watcher may be started outside the agent's environment, where
    DSH_NODE_EXECUTABLE is absent. Plain Node works because the script is a
    normal file (not inside the ASAR).
    """
    import shutil

    candidates = [
        os.environ.get("DSH_NODE_EXECUTABLE", ""),
        shutil.which("node") or "",
        str(Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "DeepSeek Harness" / "DeepSeek Harness.exe"),
    ]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return candidate
    raise SystemExit("no node executable found for zstd decoding")


def decompress(session_dir: Path, out_path: Path) -> dict:
    log = next(iter(sorted(session_dir.glob("*.zstd"))), None)
    if log is None:
        raise SystemExit(f"no .zstd log in {session_dir}")
    exe = _node_executable()
    # The decoder needs Node/PATH only; never inherit model or CI secrets.
    env = security.scrub_env()
    env["ELECTRON_RUN_AS_NODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    done = subprocess.run(
        [exe, str(NODE_SCRIPT), str(log), str(out_path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=300,
    )
    if done.returncode != 0:
        raise SystemExit("decode failed: " + (done.stderr or done.stdout)[-400:])
    try:
        return json.loads(done.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {}


def _is_notice(text: str) -> bool:
    head = text.strip().lower()
    return (
        head.startswith("[model changed:")
        or head.startswith("the user changed the approval policy")
        or head.startswith("[session")
        or head.startswith("this session is being continued")
        or head.startswith("background job ")
        or head.startswith("a background job ")
    )


def _join_text(content: list) -> str:
    parts = []
    for item in content or []:
        if isinstance(item, dict) and item.get("type") == "text":
            text = item.get("text")
            if isinstance(text, str) and text.strip():
                parts.append(text.strip())
    return "\n".join(parts)


def extract(exported: Path) -> list[dict]:
    records: list[dict] = []
    seen: set[int] = set()
    with exported.open("r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                event = json.loads(line)
            except ValueError:
                continue
            kind = event.get("type")
            seq = event.get("seq")
            if isinstance(seq, int):
                if seq in seen:
                    continue
                seen.add(seq)
            stamp = event.get("time")
            ts = (
                datetime.fromtimestamp(stamp / 1000).astimezone().isoformat(timespec="seconds")
                if isinstance(stamp, (int, float))
                else ""
            )
            data = event.get("data") or {}
            if kind == "user/message":
                source = (data.get("source") or {}).get("kind")
                if source == "user-approval":
                    continue
                text = _join_text(data.get("content") or [])
                text = REMINDER_RE.sub("", text)
                text = RUNTIME_RE.sub("", text).strip()
                if text and not _is_notice(text):
                    records.append({"ts": ts, "role": "user", "text": text})
            elif kind == "assistant/message":
                message = data.get("message") or {}
                text = _join_text(message.get("content") or [])
                if text:
                    records.append({"ts": ts, "role": "assistant", "text": text})
            elif kind == "session/title":
                title = data.get("title")
                if title:
                    records.append({"ts": ts, "role": "meta", "text": str(title)})
    return _dedupe(records)


def _norm(text: str) -> str:
    return " ".join((text or "").split())


def _similar_prefix(short: str, long: str) -> bool:
    """Treat a truncated copy as a duplicate even if it was cut mid-word."""
    a, b = _norm(short), _norm(long)
    if not a or not b:
        return False
    cut = max(20, len(a) - 8)
    return b.startswith(a[:cut])


def _dedupe(records: list[dict]) -> list[dict]:
    """Collapse the truncated-copy / full-copy pairs the log can contain."""
    out: list[dict] = []
    for record in records:
        if out and record["role"] == out[-1]["role"] == "user":
            prev, cur = out[-1]["text"].strip(), record["text"].strip()
            if prev.startswith(cur) or cur.startswith(prev) or _similar_prefix(prev, cur) or _similar_prefix(cur, prev):
                if len(cur) > len(prev):
                    out[-1] = record
                continue
        out.append(record)
    cleaned: list[dict] = []
    for index, record in enumerate(out):
        if record["role"] == "user":
            nxt = next((r for r in out[index + 1:index + 4] if r["role"] == "user"), None)
            if nxt and len(nxt["text"]) > len(record["text"]) and _similar_prefix(
                record["text"].strip(), nxt["text"].strip()
            ):
                continue
        cleaned.append(record)
    return cleaned


def write_history(project, records: list[dict]) -> Path:
    path = project.dir / "history.md"
    lines = ["# تاریخچهٔ گفتگوی اصلی", "", "> این فایل از سشن دسکتاپ استخراج شده است.", ""]
    for record in records:
        role = {"user": "کاربر", "assistant": "دستیار", "meta": "عنوان"}.get(record["role"], record["role"])
        lines.append(f"## {role} — {record['ts']}")
        lines.append(record["text"])
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def import_into(project, records: list[dict], session_id: str, replace: bool = True) -> dict:
    messages = project.dir / "messages.jsonl"
    marker = project.dir / "session-import.json"
    if replace and marker.is_file():
        # drop previously imported rows, keep native chat
        kept = []
        if messages.is_file():
            for line in messages.read_text(encoding="utf-8").splitlines():
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if not row.get("imported"):
                    kept.append(row)
        messages.write_text(
            "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in kept), encoding="utf-8"
        )
    count = 0
    imported_rows: list[dict] = []
    for record in records:
        if record["role"] == "meta":
            continue
        imported_rows.append(
            {
                "ts": record["ts"],
                "role": record["role"],
                "text": record["text"],
                "imported": True,
            }
        )
        count += 1
    kept: list[dict] = []
    if messages.is_file():
        for line in messages.read_text(encoding="utf-8").splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if not row.get("imported"):
                kept.append(row)
    merged = kept + imported_rows
    merged.sort(key=lambda row: row.get("ts") or "")
    messages.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in merged), encoding="utf-8"
    )
    history = write_history(project, records)
    title = next((r["text"] for r in reversed(records) if r["role"] == "meta"), "")
    meta_path = project.dir / "chat.json"
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {}
    except ValueError:
        meta = {}
    meta["imported_session"] = session_id
    meta["imported_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    if title:
        meta["title"] = title[:60]
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    marker.write_text(
        json.dumps({"session_id": session_id, "messages": count, "history": str(history)}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return {"messages": count, "history": str(history), "title": title}


def run(project, session_id: str) -> dict:
    session_dir = find_session(session_id)
    export_path = project.dir / "session-export.jsonl"
    stats = decompress(session_dir, export_path)
    records = extract(export_path)
    result = import_into(project, records, session_id)
    try:
        export_path.unlink()
    except OSError:
        pass
    result["session_dir"] = str(session_dir)
    result["decode"] = stats
    return result
