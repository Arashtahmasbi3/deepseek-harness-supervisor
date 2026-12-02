"""Keep a chat project in sync with the desktop session log.

One shared transcript, two surfaces:
  * desktop session log (this window)  -> imported rows in messages.jsonl
  * app chat (native rows)             -> untouched, read by the desktop agent
                                          through messages.jsonl / history.md

The loop re-reads the session log every `interval` seconds, so new turns in the
desktop window appear in the browser without running the import command by hand.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

from . import importer


def _fingerprint(session_dir: Path) -> tuple[int, int]:
    log = next(iter(sorted(session_dir.glob("*.zstd"))), None)
    if log is None:
        return (0, 0)
    stat = log.stat()
    return (stat.st_size, int(stat.st_mtime))


def sync_once(project, session_id: str, verbose: bool = True) -> dict:
    session_dir = importer.find_session(session_id)
    export_path = project.dir / "session-export.jsonl"
    stats = importer.decompress(session_dir, export_path)
    records = importer.extract(export_path)
    result = importer.import_into(project, records, session_id)
    try:
        export_path.unlink()
    except OSError:
        pass
    result["decode"] = stats
    if verbose:
        print(f"[sync] {time.strftime('%H:%M:%S')} messages={result['messages']} "
              f"frames={stats.get('frames', '?')} history={Path(result['history']).stat().st_size // 1024}KB")
    return result


def watch(project, session_id: str, interval: int = 20) -> None:
    session_dir = importer.find_session(session_id)
    print(f"[sync] watching {session_dir}")
    print(f"[sync] project  {project.dir}")
    print(f"[sync] interval {interval}s  (Ctrl+C to stop)")
    last = (0, 0)
    while True:
        try:
            fingerprint = _fingerprint(session_dir)
            if fingerprint != last:
                sync_once(project, session_id)
                last = fingerprint
        except KeyboardInterrupt:
            print("\n[sync] stopped")
            return
        except Exception as exc:  # noqa: BLE001 - keep watching
            print(f"[sync] error: {exc}")
        time.sleep(interval)


def app_messages(project, limit: int = 50) -> list[dict]:
    """Messages the app created that are not (yet) in the desktop transcript."""
    path = project.dir / "messages.jsonl"
    if not path.is_file():
        return []
    out: list[dict] = []
    for line in path.read_text(encoding="utf-8").splitlines()[-limit:]:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if not row.get("imported"):
            out.append(row)
    return out
