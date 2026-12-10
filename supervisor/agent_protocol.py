"""Versioned wire contract between the Supervisor and a Producer.

The contract is intentionally transport-neutral: the DSH adapter maps it onto
the SDK JSON-RPC protocol, while a future Codex/OpenHands adapter can map it
onto its own transport. Every message carries the mission, task, session,
revision, correlation and sequence identifiers required to attach a result to
the exact Task that caused it.
"""

from __future__ import annotations

import json
import re
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

ID_RE = re.compile(r"^[^\s/\\]{1,160}$")
TYPES = {
    "task.assign",
    "task.message",
    "task.status",
    "task.result",
    "task.error",
    "task.cancel",
    "task.ack",
    "heartbeat",
    "invalid",
}
SENDERS = {"supervisor", "producer"}
MAX_PAYLOAD_BYTES = 2 * 1024 * 1024


class ProtocolError(ValueError):
    pass


def _iso(ts: float | None = None) -> str:
    return datetime.fromtimestamp(ts if ts is not None else time.time()).astimezone().isoformat(timespec="seconds")


def _check_id(value: Any, name: str) -> str:
    text = str(value or "").strip()
    if not ID_RE.match(text):
        raise ProtocolError(f"{name} is missing or contains whitespace/slashes")
    return text


@dataclass
class AgentMessage:
    type: str
    sender: str
    recipient: str
    mission_id: str
    task_id: str
    session_id: str
    revision: int
    correlation_id: str
    sequence: int
    payload: dict = field(default_factory=dict)
    message_id: str = field(default_factory=lambda: "msg-" + uuid.uuid4().hex[:16])
    created_at: str = field(default_factory=_iso)
    sent_at: str = ""
    received_at: str = ""
    processed_at: str = ""
    ack_of: str = ""

    def __post_init__(self):
        # Validate at construction as well as on the wire boundary. Callers
        # should never be able to hold an invalid message object.
        self.validate()

    def validate(self) -> "AgentMessage":
        self.type = str(self.type or "").strip()
        if self.type not in TYPES:
            raise ProtocolError(f"unknown message type: {self.type!r}")
        self.sender = _check_id(self.sender, "sender")
        self.recipient = _check_id(self.recipient, "recipient")
        if self.sender not in SENDERS or self.recipient not in SENDERS:
            raise ProtocolError("sender/recipient must be supervisor or producer")
        self.mission_id = _check_id(self.mission_id, "mission_id")
        self.task_id = _check_id(self.task_id, "task_id")
        self.session_id = _check_id(self.session_id, "session_id")
        self.correlation_id = _check_id(self.correlation_id, "correlation_id")
        self.message_id = _check_id(self.message_id, "message_id")
        try:
            self.revision = int(self.revision)
            self.sequence = int(self.sequence)
        except (TypeError, ValueError) as exc:
            raise ProtocolError("revision and sequence must be integers") from exc
        if self.revision < 1:
            raise ProtocolError("revision must be >= 1")
        if self.sequence < 0:
            raise ProtocolError("sequence must be >= 0")
        if not isinstance(self.payload, dict):
            raise ProtocolError("payload must be an object")
        try:
            size = len(json.dumps(self.payload, ensure_ascii=False).encode("utf-8"))
        except (TypeError, ValueError) as exc:
            raise ProtocolError(f"payload is not JSON serialisable: {exc}") from exc
        if size > MAX_PAYLOAD_BYTES:
            raise ProtocolError(f"payload is too large ({size} bytes)")
        return self

    def to_dict(self) -> dict:
        self.validate()
        return {
            "message_id": self.message_id,
            "type": self.type,
            "sender": self.sender,
            "recipient": self.recipient,
            "mission_id": self.mission_id,
            "task_id": self.task_id,
            "session_id": self.session_id,
            "revision": self.revision,
            "correlation_id": self.correlation_id,
            "sequence": self.sequence,
            "payload": self.payload,
            "created_at": self.created_at,
            "sent_at": self.sent_at,
            "received_at": self.received_at,
            "processed_at": self.processed_at,
            "ack_of": self.ack_of,
        }

    @classmethod
    def from_dict(cls, raw: dict) -> "AgentMessage":
        if not isinstance(raw, dict):
            raise ProtocolError("message must be an object")
        try:
            message = cls(
                type=raw.get("type", ""),
                sender=raw.get("sender", ""),
                recipient=raw.get("recipient", ""),
                mission_id=raw.get("mission_id", ""),
                task_id=raw.get("task_id", ""),
                session_id=raw.get("session_id", ""),
                revision=raw.get("revision", 0),
                correlation_id=raw.get("correlation_id", ""),
                sequence=raw.get("sequence", 0),
                payload=raw.get("payload") if isinstance(raw.get("payload"), dict) else {},
                message_id=raw.get("message_id") or "msg-" + uuid.uuid4().hex[:16],
                created_at=raw.get("created_at") or _iso(),
                sent_at=raw.get("sent_at") or "",
                received_at=raw.get("received_at") or "",
                processed_at=raw.get("processed_at") or "",
                ack_of=raw.get("ack_of") or "",
            )
        except TypeError as exc:
            raise ProtocolError(f"invalid message shape: {exc}") from exc
        return message.validate()

    @property
    def dedupe_key(self) -> str:
        return f"{self.session_id}:{self.revision}:{self.sequence}:{self.type}"

    def ack(self, **kw) -> "AgentMessage":
        return AgentMessage(
            type="task.ack",
            sender=self.recipient,
            recipient=self.sender,
            mission_id=self.mission_id,
            task_id=self.task_id,
            session_id=self.session_id,
            revision=self.revision,
            correlation_id=self.correlation_id,
            sequence=self.sequence,
            payload={"ack_of": self.message_id, **kw},
            ack_of=self.message_id,
        ).validate()


def validate_message(raw: dict) -> AgentMessage:
    return AgentMessage.from_dict(raw)
