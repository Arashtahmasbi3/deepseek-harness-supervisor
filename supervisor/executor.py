"""Executor adapters: the only place that actually runs work.

Modes:
  script - runs a per-step command from plan.json (used to test the supervisor itself)
  dsh    - runs `dsh --profile headless` in the workspace (real DeepSeek execution)
"""

from __future__ import annotations

import os
import json
import re
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

from .settings import python_exe

DEFAULT_DSH = Path(r"D:\SepehrAI\dsh-sdk-venv\Scripts\dsh.exe")  # legacy local fallback
CREDENTIAL_MARKERS = ("MISSING_CREDENTIAL", "no API key for provider route")


@dataclass
class ExecResult:
    ok: bool
    exit_code: int
    output: str = ""
    duration_s: float = 0.0
    mode: str = ""
    command: str = ""
    error: str = ""
    meta: dict = field(default_factory=dict)


def resolve_dsh(cfg: dict) -> str:
    configured = (cfg.get("dsh_command") or "").strip()
    if configured and Path(configured).is_file():
        return configured
    env_exe = os.environ.get("DSH_EXE") or ""
    if env_exe and Path(env_exe).is_file():
        return env_exe
    found = shutil.which("dsh")
    if found:
        return found
    if DEFAULT_DSH.is_file():
        return str(DEFAULT_DSH)
    return ""


def placeholders(project, step, attempt: int) -> dict[str, str]:
    return {
        "{PY}": python_exe(),
        "{PROJECT}": str(project.dir),
        "{SCRIPTS}": str(project.dir / "scripts"),
        "{WORKSPACE}": str(project.workspace),
        "{ATTEMPT}": str(attempt),
        "{STEP_ID}": step.id,
    }


def fill(text: str, values: dict[str, str]) -> str:
    for key, value in values.items():
        text = text.replace(key, value)
    return text


def _tail(text: str, limit: int = 60000) -> str:
    text = text or ""
    return text if len(text) <= limit else "...[truncated]...\n" + text[-limit:]


def _decode(data: bytes | str | None) -> str:
    if data is None:
        return ""
    if isinstance(data, bytes):
        return data.decode("utf-8", "replace")
    return data


def task_text(project, step, gaps: list[str] | None = None, resume_note: str = "") -> str:
    from .docs import master_prompt

    rules = master_prompt(project)
    lines = [
        "You are executing exactly one step of a supervised project.",
        f"Step: {step.title}",
        "Instruction:",
        step.instruction,
        "",
        "Acceptance criteria (the auditor checks these):",
    ]
    lines.extend(f"- {item}" for item in step.acceptance)
    if gaps:
        lines += ["", "The previous attempt failed. Fix these concrete gaps:"]
        lines += [f"- {item}" for item in gaps[:6]]
    if resume_note:
        lines += ["", "RECOVERY NOTE (read the workspace and git diff first):", resume_note[:1200]]
    if rules:
        lines += ["", "PROJECT RULES (from the master prompt, always apply):", rules[:2200]]
    lines.extend(
        [
            "",
            "Rules:",
            "- Work only inside the current workspace directory.",
            "- Do the work now; do not describe future intentions.",
            "- Finish by stating what you changed and which commands you ran.",
            "",
            "End your final message with a section exactly like this:",
            "CHECKLIST:",
            "- <new follow-up work you noticed but that is NOT part of this step>",
            "If you found nothing, write: CHECKLIST: none",
        ]
    )
    return "\n".join(lines)


def run(project, step, workspace: Path, attempt: int, session_id: str = "", gaps: list[str] | None = None, resume_note: str = "") -> ExecResult:
    cfg = project.section("executor")
    mode = (cfg.get("mode") or "script").lower()
    adapter = str(cfg.get("adapter") or "headless").lower()
    timeout = float(cfg.get("timeout_s") or 1800)
    values = placeholders(project, step, attempt)

    if mode in {"agent", "sdk", "persistent"} or (mode == "dsh" and adapter in {"persistent", "sdk", "agent"}):
        session_file = Path(project.state_dir) / "agent-session.txt"
        session_id = session_file.read_text(encoding="utf-8").strip() if session_file.is_file() else ""
        return agent_exec(project, task_text(project, step, gaps=gaps, resume_note=resume_note),
                          timeout=timeout, task_id=step.id, session_id=session_id)

    if mode == "script":
        if not step.command:
            return ExecResult(False, -1, mode=mode, error="step has no command for script executor")
        command = fill(step.command, values)
        started = time.monotonic()
        from . import sandbox as sandbox_mod
        try:
            done = sandbox_mod.run(
                command, workspace, timeout=timeout,
                env={**os.environ, "SUPERVISOR_ATTEMPT": str(attempt),
                     "PYTHONIOENCODING": "utf-8"},
            )
        except Exception as exc:  # noqa: BLE001
            return ExecResult(False, -1, mode=mode, command=command,
                              error=f"{type(exc).__name__}: {exc}")
        output = _tail(_decode(getattr(done, "stdout", "")) + "\n" +
                       _decode(getattr(done, "stderr", "")))
        code = int(getattr(done, "returncode", -1))
        if code == -126:
            return ExecResult(False, -126, mode=mode, command=command,
                              error="command denied by allowlist: " + output[-400:])
        return ExecResult(
            ok=code == 0,
            exit_code=code,
            output=output,
            duration_s=time.monotonic() - started,
            mode=mode,
            command=command,
            error="" if code == 0 else output[-500:],
        )

    if mode in {"agent", "sdk"}:
        return agent_exec(project, task_text(project, step, gaps=gaps, resume_note=resume_note),
                          timeout=timeout, task_id=step.id)
    if mode == "dsh":
        return exec_dsh(
            project, task_text(project, step, gaps=gaps, resume_note=resume_note),
            session_id=session_id, timeout=timeout,
        )

    return ExecResult(False, -1, mode=mode, error=f"unknown executor mode {mode!r}")


def agent_exec(project, task: str, timeout: float = 0.0, task_id: str = "", session_id: str = "") -> ExecResult:
    """Run one step through the Producer communication layer.

    This is the bridge that lets `Supervisor` use the same session/task protocol
    as the `agent` CLI: the result is correlated by mission/task/session and the
    transport-specific DSH details stay inside the adapter.
    """
    from . import intake
    from .agent_comm import AgentCommunicationLayer

    cfg = dict(project.section("executor"))
    limit = float(timeout or cfg.get("timeout_s") or 1800)
    mission = intake.load(project)
    mission_id = (mission or {}).get("id") or f"mission-{project.name}"
    layer = AgentCommunicationLayer(root=getattr(project, "root", None))
    result: dict = {}
    try:
        result = layer.dispatch(
            mission_id,
            task_id or "step",
            task,
            workspace=project.workspace,
            producer=str(cfg.get("producer") or ""),
            timeout=limit,
            config=cfg,
            task_type="code",
            session_id=session_id,
        )
    except Exception as exc:  # noqa: BLE001 - return a structured executor failure
        result = {"ok": False, "error": f"{type(exc).__name__}: {exc}",
                  "session_id": "", "events": []}
    finally:
        try:
            layer.close(result.get("session_id") or "")
        except Exception:  # noqa: BLE001
            pass
    session = result.get("session_id") or ""
    if session:
        try:
            (project.state_dir / "agent-session.txt").write_text(session, encoding="utf-8")
        except OSError:
            pass
    events = result.get("events") or []
    if events:
        try:
            ledger = project.state_dir / "events.jsonl"
            with ledger.open("a", encoding="utf-8") as handle:
                for event in events:
                    handle.write(json.dumps({
                        "ts": time.time(), "session_id": session,
                        "task_id": task_id or "step", "event": event,
                    }, ensure_ascii=False) + "\n")
        except OSError:
            pass
    output = str(result.get("final") or "")
    error = str(result.get("error") or "")
    meta = {
        "session_id": session,
        "producer": result.get("producer"),
        "task_id": result.get("task_id"),
        "message_id": result.get("message_id"),
        "revision": result.get("revision"),
        "sequence": result.get("sequence"),
        "usage": result.get("usage") or {},
        "agent_events": len(result.get("events") or []),
    }
    return ExecResult(
        ok=bool(result.get("ok")),
        exit_code=0 if result.get("ok") else -1,
        output=output,
        duration_s=0.0,
        mode="agent",
        command=f"agent:{result.get('producer') or 'dsh'}",
        error=error,
        meta=meta,
    )


def exec_dsh(project, task: str, session_id: str = "", timeout: float = 0.0) -> ExecResult:
    """Run one headless harness turn with an arbitrary prompt."""
    cfg = project.section("executor")
    dsh = resolve_dsh(cfg)
    if not dsh:
        return ExecResult(
            False,
            -1,
            mode="dsh",
            error="dsh not found: install deepseek-harness-sdk or set executor.dsh_command",
        )
    argv = [dsh, "--profile", "headless", "--json"]
    if session_id:
        argv += ["--session-id", session_id]
    if cfg.get("permission_mode"):
        argv += ["--permission-mode", str(cfg["permission_mode"])]
    if cfg.get("approval_policy"):
        argv += ["--approval-policy", str(cfg["approval_policy"])]
    argv.append(task)
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    if cfg.get("dsh_home"):
        env["DSH_HOME"] = str(Path(cfg["dsh_home"]))
    if not env.get("DEEPSEEK_API_KEY"):
        from .settings import load_dotenv

        key = load_dotenv().get("DEEPSEEK_API_KEY", "")
        if key:
            env["DEEPSEEK_API_KEY"] = key
    from . import security as security_mod
    env = security_mod.scrub_env(env, allow_secret=True)
    limit = float(timeout or cfg.get("timeout_s") or 1800)
    started = time.monotonic()
    try:
        done = subprocess.run(
            argv,
            cwd=str(project.workspace),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=limit,
            env=env,
        )
    except subprocess.TimeoutExpired:
        return ExecResult(False, -1, mode="dsh", error=f"timeout after {limit:.0f}s")
    raw = _decode(done.stdout) + "\n" + _decode(done.stderr)
    output = _tail(extract_final_message(_decode(done.stdout)) or raw)
    session = extract_session_id(_decode(done.stdout))
    usage = extract_usage(_decode(done.stdout))
    dsh_error = extract_error(_decode(done.stdout))
    error = ""
    stale_session = False
    if any(marker in raw for marker in CREDENTIAL_MARKERS):
        error = "MISSING_CREDENTIAL: set DEEPSEEK_API_KEY for the headless executor"
    elif dsh_error:
        if re.search(r"(unknown|does not exist|not found|no such).{0,40}session", dsh_error, re.IGNORECASE) or re.search(
            r"session.{0,40}(unknown|does not exist|not found|no such)", dsh_error, re.IGNORECASE
        ):
            stale_session = True
            error = "STALE_SESSION: " + dsh_error[:400]
        elif re.search(r"(ECONN|network|fetch failed|connection|timeout|ETIMEDOUT|socket)", dsh_error, re.IGNORECASE):
            error = "NETWORK_ERROR: " + dsh_error[:400]
        elif re.search(r"(model|provider|404|not found)", dsh_error, re.IGNORECASE):
            error = "MODEL_ERROR: " + dsh_error[:400]
        else:
            error = "DSH_ERROR: " + dsh_error[:400]
    elif done.returncode != 0 and re.search(
        r"(unknown|does not exist|not found|no such).{0,40}session|session.{0,40}(unknown|does not exist|not found|no such)",
        raw,
        re.IGNORECASE,
    ):
        stale_session = True
        error = "STALE_SESSION: " + _tail(raw, 400)
    elif done.returncode != 0:
        error = f"DSH_EXIT_{done.returncode}: " + _tail(_decode(done.stderr), 400).strip()
    meta: dict = {}
    if session:
        meta["session_id"] = session
    if usage:
        meta["usage"] = usage
    if stale_session:
        meta["stale_session"] = True
    if dsh_error:
        meta["dsh_error"] = dsh_error[:1000]
    meta["raw"] = raw[-20000:]
    return ExecResult(
        ok=done.returncode == 0 and not error,
        exit_code=done.returncode,
        output=output,
        duration_s=time.monotonic() - started,
        mode="dsh",
        command=" ".join(argv[:5]) + " ...",
        error=error,
        meta=meta,
    )


def run_prompt(project, prompt: str, session_id: str = "", timeout: float = 0.0) -> ExecResult:
    """Free-form harness turn (used by the follow-up planner)."""
    return exec_dsh(project, prompt, session_id=session_id, timeout=timeout)


def extract_usage(stdout: str) -> dict:
    """Aggregate per-step token usage from `dsh --json` status events.

    DSH v4 emits one `status/step_end` event per step; its usage describes that
    step. Summing unique `(turn, step)` records is the session total. The old
    implementation took `max`, which silently reported only the last step.
    """
    from . import usage as usage_mod

    events = usage_mod.events_from_status_lines((stdout or "").splitlines())
    if not events:
        return {}
    result = usage_mod.aggregate_events(events)
    tokens = dict(result["tokens"])
    if not any(tokens.values()):
        return {}
    tokens["method"] = result["method"]
    tokens["events"] = result["events"]
    tokens["unique_events"] = result["unique"]
    tokens["uncertain"] = result["uncertain"]
    return tokens


def extract_error(stdout: str) -> str:
    """Return the last structured error event from `dsh --json` (best effort)."""
    import json as _json

    message = ""
    for line in (stdout or "").splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            event = _json.loads(line)
        except ValueError:
            continue
        if event.get("type") != "error":
            continue
        text = event.get("message") or event.get("error") or event.get("text") or ""
        if isinstance(text, str) and text.strip():
            message = text.strip()
    return message


def extract_session_id(stdout: str) -> str:
    import json as _json

    for line in (stdout or "").splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            event = _json.loads(line)
        except ValueError:
            continue
        if event.get("type") == "session" and event.get("sessionId"):
            return str(event["sessionId"])
    return ""


def extract_final_message(stdout: str) -> str:
    """Best-effort: pull the final assistant text out of `dsh --json` NDJSON.

    Tries the common field names (`text`, then `content`/`message`) and prefers
    an event marked `type == "final"`; otherwise falls back to the last non-empty
    text seen. Unknown formats degrade to the raw stream rather than crashing.
    """
    import json as _json

    final = ""
    last_text = ""
    for line in (stdout or "").splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            event = _json.loads(line)
        except ValueError:
            continue
        text = event.get("text")
        if not isinstance(text, str) or not text.strip():
            text = event.get("content") or event.get("message") or ""
        if isinstance(text, str) and text.strip():
            last_text = text.strip()
            if event.get("type") == "final":
                final = text.strip()
    return final or last_text
