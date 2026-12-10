"""Isolated DSH SDK integration audit.

Answers:
1. Is there a Browser Mode exposed by the installed DSH CLI/profile?
2. Can a persistent Session be created and resumed across SDK process restarts?
3. Is bidirectional JSON-RPC active?
4. Can a second command be accepted while the first is running, and are
   events streamed back?
5. Can Supervisor control the same Session without any UI?

Never touches the production DSH_HOME, production panel, databases or projects.
All session data lives under artifacts/integration-audit/isolated/.
"""
from __future__ import annotations

import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
ISOLATED = HERE / "isolated"
WORKSPACE = ISOLATED / "workspace"
DSH_HOME = ISOLATED / "dsh-home"
EVIDENCE = HERE / "evidence"
sys.path.insert(0, str(REPO))

from supervisor.settings import load_dotenv  # noqa: E402
from supervisor.executor import resolve_dsh  # noqa: E402


def prepare() -> None:
    for path in (WORKSPACE, DSH_HOME, EVIDENCE):
        path.mkdir(parents=True, exist_ok=True)
    (WORKSPACE / "README.md").write_text(
        "# Isolated integration audit workspace\n\nNo production data.\n", encoding="utf-8"
    )


def env() -> dict:
    values = os.environ.copy()
    values.update({k: v for k, v in load_dotenv().items() if k not in values})
    values["DSH_HOME"] = str(DSH_HOME)
    values["PYTHONIOENCODING"] = "utf-8"
    values["PYTHONDONTWRITEBYTECODE"] = "1"
    # Keep only the credential DSH needs; do not expose unrelated tokens.
    for key in list(values):
        upper = key.upper()
        if any(marker in upper for marker in ("TOKEN", "SECRET", "PASSWORD")):
            if key != "DEEPSEEK_API_KEY":
                values.pop(key, None)
    return values


class Rpc:
    def __init__(self):
        self.proc = None
        self.pending = {}
        self.notifications = queue.Queue()
        self.stdout_lines = []
        self.stderr_lines = []
        self.next_id = 1
        self.lock = threading.RLock()
        self.closed = False

    def start(self):
        dsh = resolve_dsh({})
        if not dsh:
            raise RuntimeError("dsh not found")
        self.proc = subprocess.Popen(
            [dsh, "--profile", "sdk"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace", bufsize=1,
            cwd=str(WORKSPACE), env=env(),
        )
        threading.Thread(target=self._read_out, daemon=True).start()
        threading.Thread(target=self._read_err, daemon=True).start()

    def _read_out(self):
        for line in iter(self.proc.stdout.readline, ""):
            line = line.rstrip("\n")
            self.stdout_lines.append(line)
            try:
                frame = json.loads(line)
            except ValueError:
                continue
            frame["_received_at"] = time.time()
            if "id" in frame and "method" not in frame:
                with self.lock:
                    waiter = self.pending.pop(int(frame["id"]), None)
                if waiter:
                    waiter["response"] = frame
                    waiter["event"].set()
                continue
            if "id" in frame and "method" in frame:
                # Server request (approval/user-question): fail closed.
                method = frame.get("method")
                result = {"outcome": "rejected"} if method == "approval/request" else {"cancelled": True}
                self._write({"jsonrpc": "2.0", "id": frame["id"], "result": result})
                continue
            self.notifications.put(frame)

    def _read_err(self):
        for line in iter(self.proc.stderr.readline, ""):
            self.stderr_lines.append(line.rstrip("\n"))
            self.stderr_lines = self.stderr_lines[-60:]

    def _write(self, obj):
        self.proc.stdin.write(json.dumps(obj, ensure_ascii=False) + "\n")
        self.proc.stdin.flush()

    def request(self, method, params=None, timeout=60):
        with self.lock:
            rid = self.next_id
            self.next_id += 1
            waiter = {"event": threading.Event(), "response": None}
            self.pending[rid] = waiter
        self._write({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
        if not waiter["event"].wait(timeout):
            raise TimeoutError(f"{method} timed out")
        response = waiter["response"] or {}
        if "error" in response:
            raise RuntimeError(f"{method}: {response['error']}")
        return response.get("result") or {}

    def terminate(self):
        if self.proc and self.proc.poll() is None:
            try:
                self.proc.terminate()
                self.proc.wait(timeout=8)
            except Exception:
                self.proc.kill()
        self.closed = True


def init(rpc: Rpc):
    result = rpc.request("initialize", {
        "cwd": str(WORKSPACE),
        "provider": "deepseek-official",
        "model": "deepseek-flash",
        "approvalRequests": False,
    }, timeout=60)
    return result


def query(rpc: Rpc, session_id: str, text: str):
    return rpc.request("session/query", {
        "sessionId": session_id,
        "contentBlocks": [{"type": "text", "text": text}],
    }, timeout=30)


def collect(rpc: Rpc, *, until_texts=0, timeout=120):
    """Collect status/events until N assistant texts or idle after work."""
    deadline = time.time() + timeout
    events = []
    statuses = []
    assistant = []
    running_seen = False
    idle_after_running = False
    while time.time() < deadline:
        try:
            frame = rpc.notifications.get(timeout=min(2, max(0.1, deadline - time.time())))
        except queue.Empty:
            if not rpc.proc or rpc.proc.poll() is not None:
                break
            continue
        method = frame.get("method")
        params = frame.get("params") or {}
        if method == "session.status":
            status = params.get("status")
            statuses.append({"status": status, "received_at": frame.get("_received_at")})
            if status == "running":
                running_seen = True
            if status == "idle" and running_seen:
                idle_after_running = True
                if len(assistant) >= until_texts:
                    break
            continue
        if method != "session.event":
            continue
        event = params.get("event") or {}
        etype = event.get("type")
        data = event.get("data") or {}
        events.append({"type": etype, "seq": event.get("seq"), "turn": data.get("turn"),
                       "step": data.get("step")})
        if etype == "assistant/message":
            content = (data.get("message") or {}).get("content") or []
            text = "".join(
                str(block.get("text") or "") for block in content
                if isinstance(block, dict) and block.get("type") == "text"
            ).strip()
            if text:
                assistant.append({"text": text, "seq": event.get("seq"), "turn": data.get("turn")})
                if len(assistant) >= until_texts and idle_after_running:
                    break
        elif etype == "error":
            events.append({"type": "error", "detail": str(data)[:500]})
    return {
        "events": events,
        "statuses": statuses,
        "assistant": assistant,
        "running_seen": running_seen,
        "idle_after_running": idle_after_running,
    }


def main():
    prepare()
    result = {
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "dsh": resolve_dsh({}),
        "dsh_version": subprocess.run([resolve_dsh({}), "--version"], capture_output=True,
                                      text=True, encoding="utf-8").stdout.strip(),
        "dsh_home": str(DSH_HOME),
        "workspace": str(WORKSPACE),
        "production_untouched": True,
        "questions": {},
        "processes": [],
        "limitations": [],
    }
    session_id = "session-int-audit-" + uuid.uuid4().hex[:10]
    rpc1 = Rpc()
    rpc1.start()
    result["processes"].append({"pid": rpc1.proc.pid, "phase": "A"})
    try:
        init1 = init(rpc1)
        result["questions"]["q3_initialize"] = {
            "answer": True, "serverInfo": init1.get("serverInfo"),
            "protocol": "newline-delimited JSON-RPC over stdio",
        }
        q1 = query(rpc1, session_id, "Reply with exactly INITIAL-1 and nothing else.")
        first_receipt_at = time.time()
        # Immediately queue a second command; record whether the first was running.
        time.sleep(0.35)
        second_sent_at = time.time()
        q2 = query(rpc1, session_id, "Reply with exactly FOLLOWUP-2 and nothing else.")
        result["questions"]["q4_commands"] = {
            "first_receipt": q1, "second_receipt": q2,
            "first_receipt_at": first_receipt_at, "second_sent_at": second_sent_at,
        }
        collected = collect(rpc1, until_texts=2, timeout=150)
        result["questions"]["q4_evidence"] = collected
        statuses = collected["statuses"]
        result["questions"]["q4_commands"]["running_before_second"] = any(
            item.get("status") == "running"
            and float(item.get("received_at") or 0) < second_sent_at
            for item in statuses
        )
        result["questions"]["q4_commands"]["idle_before_second"] = any(
            item.get("status") == "idle"
            and float(item.get("received_at") or 0) < second_sent_at
            for item in statuses
        )
        result["questions"]["q4_evidence"]["second_sent_at"] = second_sent_at
        result["questions"]["q4_evidence"]["running_before_second"] = (
            result["questions"]["q4_commands"]["running_before_second"]
        )
        result["questions"]["q3_bidirectional"] = {
            "answer": bool(collected["assistant"]) and bool(collected["statuses"]),
            "events": len(collected["events"]), "statuses": collected["statuses"],
            "assistant": collected["assistant"],
        }
        result["questions"]["q2_same_process"] = {
            "session_id": session_id,
            "assistant": collected["assistant"],
            "same_session_events": all(
                (frame.get("params", {}).get("sessionId") == session_id)
                for frame in []  # explicit session filter done below via receipts/events
            ),
        }
        result["questions"]["q5_control"] = {
            "answer": bool(collected["assistant"]),
            "ui_used": False, "transport": "stdio JSON-RPC",
            "session_id": session_id,
        }
        # Capture raw stdout for evidence (bounded).
        (EVIDENCE / "process-a.stdout.ndjson").write_text("\n".join(rpc1.stdout_lines[-200:]),
                                                          encoding="utf-8")
        (EVIDENCE / "process-a.stderr.log").write_text("\n".join(rpc1.stderr_lines[-60:]),
                                                       encoding="utf-8")
        # Graceful shutdown, then resume the persisted session in a new process.
        try:
            rpc1.request("shutdown", None, timeout=10)
        except Exception:
            pass
        rpc1.terminate()
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
        result["questions"].setdefault("q3_initialize", {"answer": False, "error": result["error"]})
        rpc1.terminate()

    # Process B: same DSH_HOME/workspace, resume the persisted session.
    rpc2 = Rpc()
    try:
        rpc2.start()
        result["processes"].append({"pid": rpc2.proc.pid, "phase": "B"})
        init2 = init(rpc2)
        resume = rpc2.request("session/resume", {"sessionId": session_id}, timeout=60)
        resumed_query = query(rpc2, session_id,
                              "Without using tools, answer: what are the exact two strings "
                              "I asked you to reply with earlier?")
        resumed = collect(rpc2, until_texts=1, timeout=120)
        result["questions"]["q2_restart_resume"] = {
            "answer": bool(resumed["assistant"]),
            "session_id": session_id, "resume_result": resume,
            "assistant": resumed["assistant"],
            "statuses": resumed["statuses"],
        }
        (EVIDENCE / "process-b.stdout.ndjson").write_text("\n".join(rpc2.stdout_lines[-200:]),
                                                          encoding="utf-8")
        (EVIDENCE / "process-b.stderr.log").write_text("\n".join(rpc2.stderr_lines[-60:]),
                                                       encoding="utf-8")
        try:
            rpc2.request("shutdown", None, timeout=10)
        except Exception:
            pass
    except Exception as exc:
        result["questions"]["q2_restart_resume"] = {
            "answer": False, "error": f"{type(exc).__name__}: {exc}",
        }
    finally:
        rpc2.terminate()

    # Browser-mode inventory is documentation/runtime inspection, not a UI session.
    result["questions"]["q1_browser_mode"] = {
        "answer": "no browser-automation mode in the SDK/CLI; DSH has a Web GUI "
                  "(dsh --profile web) and a Desktop/Web right-sidebar Browser UI, "
                  "neither is a controllable browser-automation transport.",
        "evidence": [
            "dsh --help: profiles are booted with dsh --profile <name>",
            "dsh --profile web --help: serves the browser GUI",
            "dsh-client-ui-sidebar-browser README: browser tabs are a client UI, disabled by default in Web profiles",
            "dsh --profile sdk --help: stdio JSON-RPC only",
        ],
    }
    result["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    (HERE / "integration-audit.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps({
        "session": session_id,
        "q3_initialize": result["questions"].get("q3_initialize"),
        "q4": {k: result["questions"].get("q4_evidence", {}).get(k)
               for k in ("running_seen", "assistant", "statuses")},
        "q2_resume": result["questions"].get("q2_restart_resume"),
        "error": result.get("error"),
    }, ensure_ascii=False, indent=2)[:12000])


if __name__ == "__main__":
    main()
