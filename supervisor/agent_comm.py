"""Supervisor-facing Producer communication layer.

`AgentCommunicationLayer` owns the transport-neutral lifecycle:

    Task -> AgentMessage -> durable outbound queue -> ProducerAdapter
         <- AgentMessage <- durable inbound queue  <- events/result
         <- ACK

The Supervisor never imports the DSH SDK wire types; only `agent_adapters.py`
does. This is the seam for a future Codex or OpenHands adapter.
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from .agent_adapters import AdapterError, ProducerAdapter, ProducerRegistry
from .agent_protocol import AgentMessage, ProtocolError
from .agent_queue import MessageQueue
from .agent_session import SessionManager


class AgentCommunicationLayer:
    def __init__(
        self,
        root: Path | None = None,
        *,
        queue_path: Path | None = None,
        sessions_path: Path | None = None,
        registry: ProducerRegistry | None = None,
        adapters: list[ProducerAdapter] | None = None,
    ):
        self.root = Path(root) if root else Path(__file__).resolve().parents[1]
        self.queue = MessageQueue(queue_path or self.root / "logs" / "agent-queue.sqlite")
        self.sessions = SessionManager(sessions_path or self.root / "logs" / "agent-sessions.json")
        self.registry = registry or ProducerRegistry(adapters)
        self.lock = threading.RLock()
        self.events_path = self.root / "logs" / "agent-events.jsonl"

    def _log_event(self, event: dict) -> None:
        try:
            self.events_path.parent.mkdir(parents=True, exist_ok=True)
            with self.events_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(event, ensure_ascii=False) + "\n")
        except OSError:
            pass

    def create_session(
        self,
        mission_id: str,
        task_id: str,
        *,
        producer: str = "",
        workspace: Path | str = ".",
        config: dict | None = None,
        session_id: str = "",
    ) -> dict:
        selected, reason = self.registry.select(
            task_type="code", requires=["streaming", "events"], preferred=producer
        )
        session = self.sessions.create(
            mission_id, task_id, selected.name, str(workspace), session_id=session_id,
            dsh_home=str((config or {}).get("dsh_home") or ""),
            profile=str((config or {}).get("profile") or ""),
        )
        if config:
            session["config"] = dict(config)
            self.sessions.update(session["session_id"], config=dict(config))
        started = selected.start(session, Path(workspace))
        if not started.get("ok"):
            self.sessions.update(session["session_id"], status="error",
                                 last_error=str(started.get("error") or "start failed"))
            raise AdapterError(str(started.get("error") or "start failed"))
        self.sessions.update(session["session_id"], status="idle", producer=selected.name)
        self._log_event({"ts": time.time(), "event": "session_started",
                         "session_id": session["session_id"], "producer": selected.name,
                         "why": reason})
        return {**session, "producer_selected": selected.name, "selection": reason}

    def dispatch(
        self,
        mission_id: str,
        task_id: str,
        prompt: str,
        *,
        workspace: Path | str = ".",
        producer: str = "",
        requires: list[str] | None = None,
        timeout: float = 300.0,
        config: dict | None = None,
        session_id: str = "",
        task_type: str = "code",
    ) -> dict:
        """Assign a task and return a result correlated to mission/task/session."""
        adapter, reason = self.registry.select(
            task_type=task_type, requires=requires or ["streaming", "events"], preferred=producer
        )
        session = None
        if session_id:
            session = self.sessions.get(session_id)
        if session is None:
            session = self.sessions.create(
                mission_id, task_id, adapter.name, str(workspace),
                session_id=session_id or "",
                dsh_home=str((config or {}).get("dsh_home") or ""),
                profile=str((config or {}).get("profile") or ""),
            )
        if config:
            session["config"] = dict(config)
            self.sessions.update(session["session_id"], config=dict(config))
        try:
            if session_id and self.sessions.get(session_id):
                started = adapter.resume(session, Path(workspace))
            else:
                started = adapter.start(session, Path(workspace))
            if not started.get("ok"):
                raise AdapterError(str(started.get("error") or "producer start failed"))
        except Exception as exc:  # noqa: BLE001
            self.sessions.update(session["session_id"], status="error",
                                 last_error=f"{type(exc).__name__}: {exc}")
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}",
                    "mission_id": mission_id, "task_id": task_id,
                    "session_id": session["session_id"], "producer": adapter.name}
        revision, sequence = self.sessions.next(session["session_id"])
        message = AgentMessage(
            type="task.assign",
            sender="supervisor",
            recipient="producer",
            mission_id=mission_id,
            task_id=task_id,
            session_id=session["session_id"],
            revision=revision,
            correlation_id=task_id,
            sequence=sequence,
            payload={"text": prompt, "producer": adapter.name, "task_type": task_type},
        )
        self.queue.enqueue(message, direction="outbound")
        self.queue.mark_sent(message.message_id)
        self._log_event({"ts": time.time(), "event": "task_assigned", "message_id": message.message_id,
                         "mission_id": mission_id, "task_id": task_id,
                         "session_id": session["session_id"], "revision": revision,
                         "sequence": sequence, "producer": adapter.name, "why": reason})
        try:
            result = adapter.send(session, prompt, timeout,
                                  on_event=lambda event: self._log_event({
                                      "ts": time.time(), "event": "producer_event",
                                      "session_id": session["session_id"],
                                      "task_id": task_id, "event_type": event.get("type"),
                                      "seq": event.get("seq"),
                                  }))
        except Exception as exc:  # noqa: BLE001
            result = {"ok": False, "error": f"{type(exc).__name__}: {exc}",
                      "session_id": session["session_id"], "events": []}
        return self._finish(session, message, result, task_id=task_id, mission_id=mission_id)

    def send_message(
        self,
        session_id: str,
        text: str,
        *,
        timeout: float = 300.0,
        task_id: str = "",
    ) -> dict:
        """Send a new message to an already-active Session."""
        session = self.sessions.get(session_id)
        if not session:
            raise KeyError(f"unknown session: {session_id}")
        adapter = self.registry.get(session.get("producer") or "dsh")
        revision, sequence = self.sessions.next(session_id)
        task = task_id or session.get("task_id") or "task-unknown"
        message = AgentMessage(
            type="task.message",
            sender="supervisor",
            recipient="producer",
            mission_id=session.get("mission_id") or "mission-unknown",
            task_id=task,
            session_id=session_id,
            revision=revision,
            correlation_id=task,
            sequence=sequence,
            payload={"text": text},
        )
        self.queue.enqueue(message, direction="outbound")
        self.queue.mark_sent(message.message_id)
        result = adapter.send(session, text, timeout)
        return self._finish(session, message, result, task_id=task,
                            mission_id=session.get("mission_id") or "mission-unknown")

    def _finish(self, session: dict, outbound: AgentMessage, result: dict,
                *, task_id: str, mission_id: str) -> dict:
        ok = bool(result.get("ok"))
        inbound = AgentMessage(
            type="task.result" if ok else "task.error",
            sender="producer",
            recipient="supervisor",
            mission_id=mission_id,
            task_id=task_id,
            session_id=session["session_id"],
            revision=outbound.revision,
            correlation_id=outbound.correlation_id,
            sequence=outbound.sequence,
            payload={
                "ok": ok,
                "final": str(result.get("final") or "")[:100000],
                "error": str(result.get("error") or "")[:2000],
                "status": result.get("status"),
                "usage": result.get("usage") or {},
                "tool_events": result.get("tool_events", 0),
            },
            ack_of=outbound.message_id,
        )
        self.queue.enqueue(inbound, direction="inbound", dedupe_key=inbound.dedupe_key)
        self.queue.mark_received(inbound.message_id)
        self.queue.mark_processed(inbound.message_id)
        if ok:
            self.queue.mark_processed(outbound.message_id)
            status = "idle"
        else:
            self.queue.fail(outbound.message_id, str(result.get("error") or "producer failed"), retry=True)
            status = "error"
        ack = inbound.ack()
        self.queue.enqueue(ack, direction="outbound", dedupe_key=ack.dedupe_key, status="acked")
        self.sessions.update(
            session["session_id"],
            status=status,
            last_final=str(result.get("final") or "")[:2000],
            last_error=str(result.get("error") or "")[:500],
            last_correlation=outbound.correlation_id,
        )
        self._log_event({"ts": time.time(), "event": "task_result", "ok": ok,
                         "message_id": inbound.message_id, "ack": ack.message_id,
                         "mission_id": mission_id, "task_id": task_id,
                         "session_id": session["session_id"], "revision": inbound.revision,
                         "sequence": inbound.sequence})
        return {
            "ok": ok,
            "mission_id": mission_id,
            "task_id": task_id,
            "session_id": session["session_id"],
            "producer": session.get("producer"),
            "message_id": outbound.message_id,
            "result_message_id": inbound.message_id,
            "ack_id": ack.message_id,
            "correlation_id": outbound.correlation_id,
            "revision": outbound.revision,
            "sequence": outbound.sequence,
            "final": result.get("final") or "",
            "error": result.get("error") or "",
            "status": result.get("status"),
            "usage": result.get("usage") or {},
            "events": result.get("events") or [],
        }

    def status(self, session_id: str) -> dict:
        session = self.sessions.get(session_id)
        if not session:
            raise KeyError(f"unknown session: {session_id}")
        adapter = self.registry.get(session.get("producer") or "dsh")
        return {**session, "adapter": adapter.status(session),
                "queue": self.queue.messages(session_id=session_id, limit=20)}

    def history(self, session_id: str = "", limit: int = 200) -> list[dict]:
        return self.queue.messages(session_id=session_id, limit=limit)

    def cancel(self, session_id: str) -> bool:
        session = self.sessions.get(session_id)
        if not session:
            return False
        adapter = self.registry.get(session.get("producer") or "dsh")
        cancelled = adapter.cancel(session)
        self.sessions.update(session_id, status="cancelled" if cancelled else "closed")
        self._log_event({"ts": time.time(), "event": "session_cancelled",
                         "session_id": session_id, "ok": cancelled})
        return cancelled

    def recover(self, session_id: str, workspace: Path | None = None) -> dict:
        session = self.sessions.get(session_id)
        if not session:
            raise KeyError(f"unknown session: {session_id}")
        config = session.get("config") or {}
        ok, reason = self.sessions.validate_resume(
            session_id,
            workspace=workspace or session.get("workspace"),
            dsh_home=str(config.get("dsh_home") or ""),
            profile=str(config.get("profile") or ""),
        )
        if not ok:
            self.sessions.update(session_id, status="error", last_error=reason[:500])
            self._log_event({"ts": time.time(), "event": "session_recover_rejected",
                             "session_id": session_id, "reason": reason})
            return {"ok": False, "session_id": session_id, "error": reason}
        adapter = self.registry.get(session.get("producer") or "dsh")
        result = adapter.resume(session, Path(workspace or session.get("workspace") or "."))
        self.sessions.update(session_id, status="idle" if result.get("ok") else "error",
                             last_error=str(result.get("error") or "")[:500])
        self._log_event({"ts": time.time(), "event": "session_recovered",
                         "session_id": session_id, "ok": bool(result.get("ok"))})
        return result

    def close(self, session_id: str) -> None:
        session = self.sessions.get(session_id)
        if not session:
            return
        self.registry.get(session.get("producer") or "dsh").close(session)
        self.sessions.close(session_id)

    def capabilities(self) -> dict:
        return self.registry.list()

    def select(self, *, task_type: str = "code", requires: list[str] | None = None,
               preferred: str = "") -> dict:
        adapter, reason = self.registry.select(task_type=task_type, requires=requires,
                                               preferred=preferred)
        return {"producer": adapter.name, "reason": reason, "capabilities": adapter.capabilities()}

    def retry(self, message_id: str) -> dict:
        return self.queue.retry(message_id)

    def dead_letters(self) -> list[dict]:
        return self.queue.dead()
