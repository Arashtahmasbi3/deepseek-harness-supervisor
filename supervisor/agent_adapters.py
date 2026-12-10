"""Producer adapters and the official DSH SDK transport.

The Supervisor speaks the transport-neutral contract in `agent_protocol.py`.
This module contains the only DSH-specific code:

* `DSHAdapter` starts `dsh --profile sdk` and speaks its newline-delimited
  JSON-RPC protocol (`initialize`, `session/query`, `session/resume`,
  `session/status` notifications, `assistant/message`, usage events).
* `HeadlessAdapter` is a fallback for a machine without the SDK profile; it
  uses the existing `dsh --profile headless --json` one-shot executor. It has
  no mid-turn steering or cancel, which is reported by capability discovery.

No official Python SDK was installed in this Desktop distribution. The
protocol package (`@deepseek-ai/dsh-sdk-protocol`) documents a newline-delimited
JSON-RPC transport; this adapter implements that wire format with the standard
library. This is checked in `docs/PHASE5-SDK-COMPAT.md`.
"""

from __future__ import annotations

import json
import os
import queue
import shutil
import subprocess
import threading
import time
from pathlib import Path
from types import SimpleNamespace

from .executor import exec_dsh, resolve_dsh
from .settings import load_dotenv


class AdapterError(RuntimeError):
    pass


class AdapterTimeout(AdapterError):
    pass


class ProducerAdapter:
    name = "base"

    def capabilities(self) -> dict:
        raise NotImplementedError

    def limits(self) -> dict:
        return {"timeout_s": 300, "max_prompt_chars": 100_000}

    def start(self, session: dict, workspace: Path) -> dict:
        return {"ok": True}

    def send(self, session: dict, text: str, timeout: float, on_event=None) -> dict:
        raise NotImplementedError

    def cancel(self, session: dict) -> bool:
        return False

    def resume(self, session: dict, workspace: Path) -> dict:
        return {"ok": False, "error": "resume not supported"}

    def close(self, session: dict) -> None:
        return None

    def status(self, session: dict) -> dict:
        return {"status": "unknown", "alive": False}


class _RpcSession:
    """One stdio JSON-RPC process with pending requests and notifications."""

    def __init__(self, argv: list[str], cwd: Path, env: dict):
        self.argv = argv
        self.cwd = Path(cwd)
        self.env = env
        self.proc: subprocess.Popen | None = None
        self.pending: dict[int, dict] = {}
        self.notifications: queue.Queue = queue.Queue()
        self.stderr_lines: list[str] = []
        self.next_id = 1
        self.lock = threading.RLock()
        self.closed = False
        self.last_error = ""

    def start(self) -> None:
        if self.proc is not None and self.proc.poll() is None:
            return
        self.proc = subprocess.Popen(
            self.argv,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            cwd=str(self.cwd),
            env=self.env,
        )
        threading.Thread(target=self._read_stdout, name="dsh-sdk-out", daemon=True).start()
        threading.Thread(target=self._read_stderr, name="dsh-sdk-err", daemon=True).start()

    def _read_stdout(self) -> None:
        assert self.proc and self.proc.stdout
        for line in iter(self.proc.stdout.readline, ""):
            line = line.strip()
            if not line:
                continue
            try:
                frame = json.loads(line)
            except ValueError:
                continue
            if not isinstance(frame, dict):
                continue
            if "id" in frame and "method" not in frame:
                with self.lock:
                    waiter = self.pending.pop(int(frame["id"]), None)
                if waiter:
                    waiter["response"] = frame
                    waiter["event"].set()
                continue
            if "id" in frame and "method" in frame:
                # Server-to-client request: approvals/questions fail closed.
                method = frame.get("method")
                result = {"outcome": "rejected"} if method == "approval/request" else {"cancelled": True}
                try:
                    self._write({"jsonrpc": "2.0", "id": frame["id"], "result": result})
                except OSError:
                    pass
                continue
            self.notifications.put(frame)

    def _read_stderr(self) -> None:
        assert self.proc and self.proc.stderr
        for line in iter(self.proc.stderr.readline, ""):
            self.stderr_lines.append(line.rstrip())
            self.stderr_lines = self.stderr_lines[-30:]

    def _write(self, frame: dict) -> None:
        if not self.proc or not self.proc.stdin:
            raise AdapterError("SDK process is not running")
        self.proc.stdin.write(json.dumps(frame, ensure_ascii=False) + "\n")
        self.proc.stdin.flush()

    def request(self, method: str, params=None, timeout: float = 30.0) -> dict:
        with self.lock:
            request_id = self.next_id
            self.next_id += 1
            waiter = {"event": threading.Event(), "response": None}
            self.pending[request_id] = waiter
        self._write({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params})
        if not waiter["event"].wait(timeout=max(0.1, float(timeout))):
            with self.lock:
                self.pending.pop(request_id, None)
            raise AdapterTimeout(f"{method} timed out after {timeout:.1f}s")
        response = waiter.get("response") or {}
        if "error" in response:
            raise AdapterError(f"{method}: {response['error'].get('message') or response['error']}")
        return response.get("result") or {}

    def notify(self, method: str, params=None) -> None:
        self._write({"jsonrpc": "2.0", "method": method, "params": params})

    def alive(self) -> bool:
        return bool(self.proc and self.proc.poll() is None)

    def terminate(self) -> None:
        self.closed = True
        if not self.proc:
            return
        try:
            if self.proc.poll() is None:
                self.proc.terminate()
                try:
                    self.proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self.proc.kill()
        except OSError:
            pass

    def stderr(self) -> str:
        return "\n".join(self.stderr_lines[-10:])


class DSHAdapter(ProducerAdapter):
    name = "dsh"

    def __init__(self):
        self._sessions: dict[str, _RpcSession] = {}
        self._state: dict[str, dict] = {}
        self._lock = threading.RLock()
        self._help_cache: bool | None = None
        self._version_cache: str = ""

    def _dsh_version(self) -> str:
        if self._version_cache:
            return self._version_cache
        dsh = resolve_dsh({})
        if not dsh:
            return ""
        try:
            done = subprocess.run(
                [dsh, "--version"], capture_output=True, text=True, timeout=10,
                encoding="utf-8", errors="replace",
            )
            self._version_cache = (done.stdout or done.stderr or "").strip().splitlines()[0][:80]
        except (OSError, subprocess.SubprocessError, IndexError):
            self._version_cache = ""
        return self._version_cache

    def capabilities(self) -> dict:
        version = self._dsh_version()
        return {
            "producer": "dsh",
            "sdk_profile": bool(self.sdk_available()),
            "sdk_version": version or "unknown",
            "sdk_compatible": version == "0.2.2-rc.5",
            "protocol": "deepseek-harness-sdk-runtime/0.0.1",
            "streaming": True,
            "events": True,
            "mid_turn_prompt": True,
            "cancel": "process",
            "resume": True,
            "session_close": False,
            "approval_requests": False,
            "tool_status": "events",
            "structured_result": True,
        }

    def limits(self) -> dict:
        return {
            "timeout_s": 300,
            "max_prompt_chars": 200_000,
            "max_concurrent_sessions": 8,
            "known_limitations": [
                "SDK has no per-prompt result and no prompt/session cancel RPC",
                "cancel is process termination; recovery uses session/resume",
            ],
        }

    def sdk_available(self) -> bool:
        if self._help_cache is not None:
            return self._help_cache
        dsh = resolve_dsh({})
        if not dsh:
            self._help_cache = False
            return False
        try:
            done = subprocess.run(
                [dsh, "--profile", "sdk", "--help"],
                capture_output=True, text=True, timeout=10,
                encoding="utf-8", errors="replace",
            )
            self._help_cache = done.returncode == 0 and "SDK clients" in (done.stdout or "")
        except (OSError, subprocess.SubprocessError):
            self._help_cache = False
        return self._help_cache

    def _env(self, session: dict) -> dict:
        env = os.environ.copy()
        env.update({k: v for k, v in load_dotenv().items() if k not in env})
        cfg = session.get("config") or {}
        if cfg.get("dsh_home"):
            env["DSH_HOME"] = str(cfg["dsh_home"])
        if cfg.get("permission_mode"):
            env["DSH_PERMISSION_MODE"] = str(cfg["permission_mode"])
        from .security import scrub_env
        return scrub_env(env, allow_secret=True)

    def start(self, session: dict, workspace: Path) -> dict:
        sid = session["session_id"]
        with self._lock:
            existing = self._sessions.get(sid)
            if existing and existing.alive() and self._state.get(sid, {}).get("initialized"):
                return {"ok": True, **self._state[sid]}
            cfg = session.get("config") or {}
            dsh = resolve_dsh(cfg)
            if not dsh:
                raise AdapterError("dsh not found")
            rpc = _RpcSession([dsh, "--profile", "sdk"], Path(workspace), self._env(session))
            rpc.start()
            params = {
                "cwd": str(Path(workspace)),
                "provider": str(cfg.get("provider") or "deepseek-official"),
                "model": str(cfg.get("model") or "deepseek-flash"),
                "approvalRequests": False,
            }
            if cfg.get("reasoning_effort"):
                params["reasoningEffort"] = str(cfg["reasoning_effort"])
            if cfg.get("max_tokens"):
                params["maxTokens"] = int(cfg["max_tokens"])
            try:
                result = rpc.request("initialize", params, timeout=45)
            except Exception:
                rpc.terminate()
                raise
            server = (result.get("serverInfo") or {})
            if server.get("name") != "deepseek-harness-sdk-runtime":
                rpc.terminate()
                raise AdapterError(f"unexpected SDK server: {server}")
            self._sessions[sid] = rpc
            self._state[sid] = {
                "initialized": True,
                "server": server,
                "status": "idle",
                "last_final": "",
                "tool_events": 0,
            }
            return {"ok": True, "session_id": sid, "server": server}

    def send(self, session: dict, text: str, timeout: float, on_event=None) -> dict:
        sid = session["session_id"]
        self.start(session, Path(session.get("workspace") or "."))
        rpc = self._sessions[sid]
        # Drain notifications left over from a previous turn.
        while True:
            try:
                rpc.notifications.get_nowait()
            except queue.Empty:
                break
        content = [{"type": "text", "text": str(text)}]
        try:
            receipt = rpc.request(
                "session/query",
                {"sessionId": sid, "contentBlocks": content},
                timeout=min(30.0, timeout),
            )
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "session_id": sid, "error": f"{type(exc).__name__}: {exc}",
                    "status": "error", "events": []}
        if receipt.get("kind") == "command":
            return {"ok": True, "session_id": sid, "receipt": receipt,
                    "final": "", "status": "command", "events": []}
        deadline = time.time() + max(1.0, float(timeout))
        running_seen = False
        final = ""
        usage = {}
        events = []
        tool_events = 0
        error = ""
        while time.time() < deadline:
            try:
                frame = rpc.notifications.get(timeout=min(2.0, max(0.05, deadline - time.time())))
            except queue.Empty:
                if not rpc.alive():
                    error = "SDK process exited: " + rpc.stderr()
                    break
                continue
            method = frame.get("method")
            params = frame.get("params") or {}
            if method == "session.status":
                status = params.get("status")
                self._state[sid]["status"] = status
                if status == "running":
                    running_seen = True
                if status == "idle" and running_seen:
                    events.append({"type": "session.status", "status": "idle"})
                    break
                continue
            if method != "session.event":
                continue
            event = params.get("event") or {}
            etype = event.get("type")
            data = event.get("data") or {}
            if etype == "assistant/message":
                content_blocks = (data.get("message") or {}).get("content") or []
                text_parts = [
                    str(block.get("text") or "") for block in content_blocks
                    if isinstance(block, dict) and block.get("type") == "text"
                ]
                if any(text_parts):
                    final = "".join(text_parts)
                raw_usage = data.get("usage") or {}
                if raw_usage:
                    usage = {
                        "input": int(raw_usage.get("inputTokens") or 0),
                        "output": int(raw_usage.get("outputTokens") or 0),
                        "cache_read": int(raw_usage.get("cacheReadTokens") or 0),
                        "cache_write": int(raw_usage.get("cacheWriteTokens") or 0),
                        "total": int(raw_usage.get("totalTokens") or 0),
                    }
            elif etype == "tool/call":
                tool_events += 1
            elif etype == "error":
                error = str(data.get("message") or data.get("error") or "agent error")[:1000]
            event_summary = {"type": etype, "seq": event.get("seq"), "turn": data.get("turn"),
                             "step": data.get("step")}
            events.append(event_summary)
            if on_event is not None:
                try:
                    on_event(event)
                except Exception:  # noqa: BLE001
                    pass
        if not error and not final and not rpc.alive():
            error = "SDK process exited: " + rpc.stderr()
        if not final and not error and time.time() >= deadline:
            error = f"timeout after {timeout:.1f}s"
        self._state[sid].update({"last_final": final, "usage": usage, "tool_events": tool_events,
                                 "last_error": error, "status": "idle" if not error else "error"})
        return {
            "ok": not error,
            "session_id": sid,
            "receipt": receipt,
            "final": final,
            "usage": usage,
            "events": events[-200:],
            "tool_events": tool_events,
            "status": "idle" if not error else "error",
            "error": error,
        }

    def cancel(self, session: dict) -> bool:
        sid = session["session_id"]
        rpc = self._sessions.pop(sid, None)
        if rpc:
            rpc.terminate()
            self._state[sid] = {**self._state.get(sid, {}), "status": "cancelled"}
            return True
        return False

    def resume(self, session: dict, workspace: Path) -> dict:
        sid = session["session_id"]
        self._sessions.pop(sid, None)
        self._state.pop(sid, None)
        self.start(session, workspace)
        rpc = self._sessions[sid]
        try:
            rpc.request("session/resume", {"sessionId": sid}, timeout=45)
        except Exception as exc:  # noqa: BLE001
            rpc.terminate()
            self._sessions.pop(sid, None)
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        self._state[sid]["initialized"] = True
        return {"ok": True, "session_id": sid, "resumed": True}

    def close(self, session: dict) -> None:
        sid = session["session_id"]
        rpc = self._sessions.pop(sid, None)
        if rpc:
            try:
                rpc.request("shutdown", None, timeout=5)
            except Exception:  # noqa: BLE001
                pass
            rpc.terminate()
        self._state.pop(sid, None)

    def status(self, session: dict) -> dict:
        sid = session["session_id"]
        rpc = self._sessions.get(sid)
        return {
            "status": self._state.get(sid, {}).get("status", "idle" if rpc and rpc.alive() else "closed"),
            "alive": bool(rpc and rpc.alive()),
            "initialized": bool(self._state.get(sid, {}).get("initialized")),
            "last_error": self._state.get(sid, {}).get("last_error", ""),
            "tool_events": self._state.get(sid, {}).get("tool_events", 0),
        }


class HeadlessAdapter(ProducerAdapter):
    name = "headless"

    def capabilities(self) -> dict:
        return {
            "producer": "headless",
            "streaming": False,
            "events": "final-only",
            "mid_turn_prompt": False,
            "cancel": False,
            "resume": True,
            "session_close": True,
            "structured_result": True,
        }

    def limits(self) -> dict:
        return {"timeout_s": 300, "max_prompt_chars": 100_000,
                "known_limitations": ["one task per process", "no live steering", "no cancel"]}

    def send(self, session: dict, text: str, timeout: float, on_event=None) -> dict:
        cfg = session.get("config") or {}
        stub = SimpleNamespace(workspace=Path(session.get("workspace") or "."),
                               section=lambda name: cfg.get(name, {}))
        result = exec_dsh(stub, str(text), session_id=session.get("session_id") or "",
                          timeout=timeout)
        if on_event is not None:
            on_event({"type": "final", "text": result.output, "ok": result.ok})
        return {
            "ok": bool(result.ok),
            "session_id": session.get("session_id"),
            "final": result.output,
            "events": [{"type": "final"}],
            "status": "idle" if result.ok else "error",
            "error": result.error,
            "usage": result.meta.get("usage") if isinstance(result.meta, dict) else {},
        }

    def resume(self, session: dict, workspace: Path) -> dict:
        return {"ok": True, "session_id": session.get("session_id"), "resumed": True}

    def close(self, session: dict) -> None:
        return None


class ProducerRegistry:
    """Capability discovery and task-based producer selection."""

    def __init__(self, adapters: list[ProducerAdapter] | None = None):
        self.adapters = {a.name: a for a in (adapters or [DSHAdapter(), HeadlessAdapter()])}

    def get(self, name: str) -> ProducerAdapter:
        adapter = self.adapters.get(name)
        if not adapter:
            raise AdapterError(f"unknown producer: {name}")
        return adapter

    def list(self) -> dict:
        return {name: adapter.capabilities() for name, adapter in self.adapters.items()}

    def select(self, *, task_type: str = "code", requires: list[str] | None = None,
               preferred: str = "") -> tuple[ProducerAdapter, str]:
        requires = list(requires or [])
        if preferred:
            try:
                return self.get(preferred), "explicit preference"
            except AdapterError:
                pass
        dsh = self.adapters.get("dsh")
        headless = self.adapters.get("headless")
        caps = dsh.capabilities() if dsh else {}
        if any(req in {"streaming", "events", "mid_turn_prompt", "resume"} for req in requires):
            if dsh and caps.get("sdk_profile"):
                return dsh, "requires streaming/events; DSH SDK available"
            if headless:
                return headless, "DSH SDK unavailable; headless fallback"
        if task_type in {"long_running", "interactive", "self_correcting"} and dsh and caps.get("sdk_profile"):
            return dsh, f"{task_type} prefers SDK"
        if headless:
            return headless, "short one-shot task"
        if dsh:
            return dsh, "only registered adapter"
        first = next(iter(self.adapters.values()), None)
        if first is None:
            raise AdapterError("no producer adapters registered")
        return first, "first registered adapter"
