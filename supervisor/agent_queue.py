"""Durable message queue with idempotency, retry and a dead-letter queue."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from datetime import datetime
from pathlib import Path

from .agent_protocol import AgentMessage

SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    message_id TEXT PRIMARY KEY,
    direction TEXT NOT NULL,
    type TEXT NOT NULL,
    mission_id TEXT NOT NULL,
    task_id TEXT NOT NULL,
    session_id TEXT NOT NULL,
    revision INTEGER NOT NULL,
    correlation_id TEXT NOT NULL,
    sequence INTEGER NOT NULL,
    sender TEXT NOT NULL,
    recipient TEXT NOT NULL,
    payload TEXT NOT NULL,
    status TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 3,
    dedupe_key TEXT NOT NULL UNIQUE,
    ack_of TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    sent_at TEXT NOT NULL DEFAULT '',
    received_at TEXT NOT NULL DEFAULT '',
    processed_at TEXT NOT NULL DEFAULT '',
    error TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session_id, sequence);
CREATE INDEX IF NOT EXISTS idx_messages_status ON messages(status, direction);
"""


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


class MessageQueue:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else Path("logs") / "agent-queue.sqlite"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        with self.lock:
            self.conn.executescript(SCHEMA)
            self.conn.commit()

    def close(self) -> None:
        with self.lock:
            self.conn.close()

    def enqueue(
        self,
        message: AgentMessage,
        direction: str = "outbound",
        *,
        dedupe_key: str = "",
        max_attempts: int = 3,
        status: str = "pending",
    ) -> dict:
        message.validate()
        direction = "inbound" if str(direction).lower().startswith("in") else "outbound"
        key = dedupe_key or message.dedupe_key
        with self.lock:
            self.conn.execute(
                """
                INSERT OR IGNORE INTO messages
                (message_id, direction, type, mission_id, task_id, session_id,
                 revision, correlation_id, sequence, sender, recipient, payload,
                 status, attempts, max_attempts, dedupe_key, ack_of, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?)
                """,
                (
                    message.message_id, direction, message.type, message.mission_id,
                    message.task_id, message.session_id, message.revision,
                    message.correlation_id, message.sequence, message.sender,
                    message.recipient, json.dumps(message.payload, ensure_ascii=False),
                    status, max(1, int(max_attempts)), key, message.ack_of,
                    message.created_at,
                ),
            )
            self.conn.commit()
            row = self.conn.execute(
                "SELECT * FROM messages WHERE dedupe_key = ? OR message_id = ?",
                (key, message.message_id),
            ).fetchone()
            return dict(row) if row else {}

    def get(self, message_id: str) -> dict | None:
        with self.lock:
            row = self.conn.execute("SELECT * FROM messages WHERE message_id = ?", (message_id,)).fetchone()
            return dict(row) if row else None

    def by_dedupe(self, key: str) -> dict | None:
        with self.lock:
            row = self.conn.execute("SELECT * FROM messages WHERE dedupe_key = ?", (key,)).fetchone()
            return dict(row) if row else None

    def messages(
        self,
        *,
        session_id: str = "",
        direction: str = "",
        status: str = "",
        limit: int = 500,
    ) -> list[dict]:
        clauses = []
        values: list = []
        if session_id:
            clauses.append("session_id = ?")
            values.append(session_id)
        if direction:
            clauses.append("direction = ?")
            values.append(direction)
        if status:
            clauses.append("status = ?")
            values.append(status)
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        values.append(max(1, min(5000, int(limit))))
        with self.lock:
            rows = self.conn.execute(
                f"SELECT * FROM messages {where} ORDER BY rowid DESC LIMIT ?", values
            ).fetchall()
            return [dict(row) for row in rows]

    def mark_sent(self, message_id: str) -> None:
        self._update(message_id, status="sent", sent_at=_now())

    def mark_received(self, message_id: str) -> None:
        self._update(message_id, status="received", received_at=_now())

    def mark_processed(self, message_id: str) -> None:
        self._update(message_id, status="processed", processed_at=_now(), error="")

    def mark_ack(self, message_id: str, ack_id: str) -> None:
        self._update(message_id, status="acked", processed_at=_now(), ack_of=ack_id)

    def fail(self, message_id: str, error: str, retry: bool = True, backoff: float = 0.0) -> dict:
        with self.lock:
            row = self.get(message_id)
            if not row:
                return {}
            attempts = int(row["attempts"] or 0) + 1
            max_attempts = int(row["max_attempts"] or 1)
            status = "retry_wait" if retry and attempts < max_attempts else "dead"
            self.conn.execute(
                "UPDATE messages SET attempts = ?, status = ?, error = ?, processed_at = ? WHERE message_id = ?",
                (attempts, status, str(error)[:1000], _now(), message_id),
            )
            self.conn.commit()
            return self.get(message_id) or {}

    def dead_letter(self, message_id: str, error: str) -> dict:
        with self.lock:
            self.conn.execute(
                "UPDATE messages SET status = 'dead', error = ?, processed_at = ? WHERE message_id = ?",
                (str(error)[:1000], _now(), message_id),
            )
            self.conn.commit()
            return self.get(message_id) or {}

    def retry(self, message_id: str) -> dict:
        with self.lock:
            self.conn.execute(
                "UPDATE messages SET status = 'pending', error = '' WHERE message_id = ? AND status IN ('retry_wait','dead')",
                (message_id,),
            )
            self.conn.commit()
            return self.get(message_id) or {}

    def pending(self, direction: str = "outbound") -> list[dict]:
        with self.lock:
            rows = self.conn.execute(
                "SELECT * FROM messages WHERE direction = ? AND status IN ('pending','retry_wait') ORDER BY rowid ASC",
                (direction,),
            ).fetchall()
            return [dict(row) for row in rows]

    def dead(self) -> list[dict]:
        with self.lock:
            rows = self.conn.execute(
                "SELECT * FROM messages WHERE status = 'dead' ORDER BY rowid ASC"
            ).fetchall()
            return [dict(row) for row in rows]

    def stats(self) -> dict:
        with self.lock:
            rows = self.conn.execute(
                "SELECT direction, status, COUNT(*) AS n FROM messages GROUP BY direction, status"
            ).fetchall()
            return {(r["direction"], r["status"]): r["n"] for r in rows}

    def _update(self, message_id: str, **fields) -> None:
        if not fields:
            return
        columns = ", ".join(f"{key} = ?" for key in fields)
        values = list(fields.values()) + [message_id]
        with self.lock:
            self.conn.execute(f"UPDATE messages SET {columns} WHERE message_id = ?", values)
            self.conn.commit()
