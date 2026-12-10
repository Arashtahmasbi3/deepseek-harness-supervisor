"""Phase 5 tests: protocol, durable queue, sessions and producer adapters."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from supervisor.agent_adapters import ProducerAdapter, ProducerRegistry  # noqa: E402
from supervisor.agent_comm import AgentCommunicationLayer  # noqa: E402
from supervisor.agent_protocol import AgentMessage, ProtocolError, validate_message  # noqa: E402
from supervisor.agent_queue import MessageQueue  # noqa: E402
from supervisor.agent_session import SessionManager  # noqa: E402


def msg(**kw):
    data = dict(
        type="task.assign", sender="supervisor", recipient="producer",
        mission_id="m1", task_id="t1", session_id="s1", revision=1,
        correlation_id="t1", sequence=1, payload={"text": "do"},
    )
    data.update(kw)
    return AgentMessage(**data)


class FakeAdapter(ProducerAdapter):
    name = "fake"

    def __init__(self):
        self.calls: list[tuple[str, str]] = []
        self.closed = False
        self.cancelled = False
        self.resumed = False

    def capabilities(self):
        return {"producer": "fake", "streaming": True, "events": True,
                "mid_turn_prompt": True, "cancel": True, "resume": True}

    def start(self, session, workspace):
        self.calls.append(("start", session["session_id"]))
        return {"ok": True}

    def send(self, session, text, timeout, on_event=None):
        self.calls.append(("send", text))
        if on_event:
            on_event({"type": "assistant/message", "seq": 1})
        return {"ok": True, "final": "done:" + text, "status": "idle",
                "events": [{"type": "assistant/message"}], "usage": {"total": 3}}

    def cancel(self, session):
        self.cancelled = True
        return True

    def resume(self, session, workspace):
        self.resumed = True
        return {"ok": True}

    def close(self, session):
        self.closed = True


class TestMessageProtocol(unittest.TestCase):
    def test_valid_round_trip(self):
        message = msg()
        raw = message.to_dict()
        again = validate_message(raw)
        self.assertEqual(again.message_id, message.message_id)
        self.assertEqual(again.correlation_id, "t1")

    def test_invalid_fields_are_rejected(self):
        with self.assertRaises(ProtocolError):
            msg(type="not-a-type")
        with self.assertRaises(ProtocolError):
            msg(sender="unknown")
        with self.assertRaises(ProtocolError):
            msg(revision=0)
        with self.assertRaises(ProtocolError):
            msg(task_id="bad/id")

    def test_ack_links_to_original(self):
        original = msg()
        ack = original.ack(ok=True)
        self.assertEqual(ack.type, "task.ack")
        self.assertEqual(ack.ack_of, original.message_id)
        self.assertEqual(ack.payload["ack_of"], original.message_id)


class TestMessageQueue(unittest.TestCase):
    def setUp(self):
        self.path = Path(tempfile.mkdtemp(prefix="q-")) / "queue.sqlite"
        self.queue = MessageQueue(self.path)

    def test_persist_and_idempotent_enqueue(self):
        message = msg()
        first = self.queue.enqueue(message)
        second = self.queue.enqueue(message)
        self.assertEqual(first["message_id"], second["message_id"])
        self.assertEqual(len(self.queue.messages()), 1)

    def test_retry_and_dead_letter(self):
        message = msg()
        row = self.queue.enqueue(message, max_attempts=2)
        self.assertEqual(row["status"], "pending")
        failed = self.queue.fail(message.message_id, "temporary")
        self.assertEqual(failed["status"], "retry_wait")
        failed = self.queue.fail(message.message_id, "again")
        self.assertEqual(failed["status"], "dead")
        self.assertTrue(self.queue.dead())
        self.queue.retry(message.message_id)
        self.assertEqual(self.queue.get(message.message_id)["status"], "pending")

    def test_survives_reopen(self):
        message = msg(session_id="s2")
        self.queue.enqueue(message)
        self.queue.close()
        reopened = MessageQueue(self.path)
        self.assertEqual(reopened.get(message.message_id)["task_id"], "t1")
        self.assertEqual(reopened.pending()[0]["session_id"], "s2")


class TestSessionManager(unittest.TestCase):
    def test_revision_sequence_persist(self):
        path = Path(tempfile.mkdtemp(prefix="sess-")) / "sessions.json"
        manager = SessionManager(path)
        record = manager.create("m1", "t1", "fake", ".")
        self.assertEqual(record["revision"], 0)
        self.assertEqual(manager.next(record["session_id"]), (1, 1))
        self.assertEqual(manager.next(record["session_id"]), (2, 2))
        manager.update(record["session_id"], status="idle")
        reopened = SessionManager(path)
        self.assertEqual(reopened.get(record["session_id"])["revision"], 2)


class TestCommunicationLayer(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="comm-"))
        self.fake = FakeAdapter()
        self.layer = AgentCommunicationLayer(
            root=self.root, adapters=[self.fake],
            queue_path=self.root / "queue.sqlite",
            sessions_path=self.root / "sessions.json",
        )

    def test_dispatch_links_result_to_task_and_ack(self):
        result = self.layer.dispatch("m1", "t1", "write code", workspace=self.root)
        self.assertTrue(result["ok"])
        self.assertEqual(result["mission_id"], "m1")
        self.assertEqual(result["task_id"], "t1")
        self.assertEqual(result["correlation_id"], "t1")
        self.assertEqual(result["revision"], 1)
        self.assertEqual(result["sequence"], 1)
        self.assertEqual(result["final"], "done:write code")
        self.assertTrue(result["result_message_id"])
        messages = self.layer.history(result["session_id"])
        types = {item["type"] for item in messages}
        self.assertIn("task.assign", types)
        self.assertIn("task.result", types)
        self.assertIn("task.ack", types)
        ack = next(item for item in messages if item["type"] == "task.ack")
        self.assertEqual(ack["ack_of"], result["result_message_id"])

    def test_followup_uses_same_session_and_next_revision(self):
        first = self.layer.dispatch("m1", "t1", "one", workspace=self.root)
        second = self.layer.send_message(first["session_id"], "two", task_id="t1")
        self.assertEqual(second["session_id"], first["session_id"])
        self.assertEqual(second["revision"], 2)
        self.assertEqual(second["sequence"], 2)
        self.assertEqual(second["final"], "done:two")
        self.assertEqual([call for call in self.fake.calls if call[0] == "send"],
                         [("send", "one"), ("send", "two")])

    def test_cancel_and_recover(self):
        result = self.layer.dispatch("m1", "t1", "one", workspace=self.root)
        self.assertTrue(self.layer.cancel(result["session_id"]))
        self.assertTrue(self.fake.cancelled)
        self.assertTrue(self.layer.recover(result["session_id"])["ok"])
        self.assertTrue(self.fake.resumed)

    def test_producer_selection_and_capabilities(self):
        caps = self.layer.capabilities()
        self.assertIn("fake", caps)
        selected = self.layer.select(task_type="interactive", requires=["streaming"])
        self.assertEqual(selected["producer"], "fake")
        self.assertTrue(selected["capabilities"]["streaming"])

    def test_protocol_errors_do_not_create_messages(self):
        with self.assertRaises(KeyError):
            self.layer.send_message("missing", "x")
        self.assertEqual(self.layer.history(), [])


class TestSupervisorExecutorBridge(unittest.TestCase):
    def test_agent_executor_returns_correlated_result(self):
        from types import SimpleNamespace
        from unittest import mock
        from supervisor import executor

        root = Path(tempfile.mkdtemp(prefix="agent-exec-"))
        state = root / "state"
        state.mkdir()

        class FakeLayer:
            def __init__(self, **kw):
                pass

            def dispatch(self, mission_id, task_id, prompt, **kw):
                return {"ok": True, "mission_id": mission_id, "task_id": task_id,
                        "session_id": "session-bridge", "producer": "fake",
                        "message_id": "msg-1", "revision": 1, "sequence": 1,
                        "final": "BRIDGE", "error": "", "usage": {"total": 3},
                        "events": [{"type": "assistant/message"}]}

            def close(self, session_id):
                pass

        project = SimpleNamespace(
            name="bridge", root=root, state_dir=state, workspace=root,
            section=lambda name: {"timeout_s": 5},
        )
        with mock.patch("supervisor.agent_comm.AgentCommunicationLayer", FakeLayer):
            result = executor.agent_exec(project, "do it", timeout=5, task_id="t1")
        self.assertTrue(result.ok)
        self.assertEqual(result.output, "BRIDGE")
        self.assertEqual(result.meta["session_id"], "session-bridge")
        self.assertEqual(result.meta["task_id"], "t1")


class TestProducerRegistry(unittest.TestCase):
    def test_capability_discovery(self):
        fake = FakeAdapter()
        registry = ProducerRegistry([fake])
        listed = registry.list()
        self.assertIn("fake", listed)
        adapter, reason = registry.select(task_type="code", requires=["streaming"])
        self.assertIs(adapter, fake)
        self.assertIn("first", reason)

    def test_explicit_preference_wins(self):
        fake = FakeAdapter()
        registry = ProducerRegistry([fake])
        adapter, reason = registry.select(preferred="fake")
        self.assertIs(adapter, fake)
        self.assertIn("explicit", reason)


if __name__ == "__main__":
    unittest.main(verbosity=2)
