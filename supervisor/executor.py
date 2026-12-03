"""Executor adapters: the only place that actually runs work.

Modes:
  script - runs a per-step command from plan.json (used to test the supervisor itself)
  dsh    - runs `dsh --profile headless` in the workspace (real DeepSeek execution)
"""

from __future__ import annotations

import os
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


def task_text(project, step, gaps: list[str] | None = None) -> str:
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


def run(project, step, workspace: Path, attempt: int, session_id: str = "", gaps: list[str] | None = None) -> ExecResult:
    cfg = project.section("executor")
    mode = (cfg.get("mode") or "script").lower()
    timeout = float(cfg.get("timeout_s") or 1800)
    values = placeholders(project, step, attempt)

    if mode == "script":
        if not step.command:
            return ExecResult(False, -1, mode=mode, error="step has no command for script executor")
        command = fill(step.command, values)
        started = time.monotonic()
        try:
            done = subprocess.run(
                command,
                cwd=str(workspace),
                shell=True,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                env={**os.environ, "SUPERVISOR_ATTEMPT": str(attempt), "PYTHONIOENCODING": "utf-8"},
            )
        except subprocess.TimeoutExpired:
            return ExecResult(False, -1, mode=mode, command=command, error=f"timeout after {timeout:.0f}s")
        output = _tail(_decode(done.stdout) + "\n" + _decode(done.stderr))
        return ExecResult(
            ok=done.returncode == 0,
            exit_code=done.returncode,
            output=output,
            duration_s=time.monotonic() - started,
            mode=mode,
            command=command,
        )

    if mode == "dsh":
        return exec_dsh(project, task_text(project, step, gaps=gaps), session_id=session_id, timeout=timeout)

    return ExecResult(False, -1, mode=mode, error=f"unknown executor mode {mode!r}")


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
    error = ""
    if any(marker in raw for marker in CREDENTIAL_MARKERS):
        error = "MISSING_CREDENTIAL: set DEEPSEEK_API_KEY for the headless executor"
    meta: dict = {}
    if session:
        meta["session_id"] = session
    if usage:
        meta["usage"] = usage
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
    """Collect token usage reported by the last `status` events."""
    import json as _json

    total = {"input": 0, "output": 0, "cache_read": 0, "total": 0}
    for line in (stdout or "").splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            event = _json.loads(line)
        except ValueError:
            continue
        usage = event.get("usage")
        if isinstance(usage, dict):
            total["input"] = max(total["input"], int(usage.get("inputTokens") or 0))
            total["output"] = max(total["output"], int(usage.get("outputTokens") or 0))
            total["cache_read"] = max(total["cache_read"], int(usage.get("cacheReadTokens") or 0))
            total["total"] = max(total["total"], int(usage.get("totalTokens") or 0))
    if not any(total.values()):
        return {}
    if not total["total"]:
        total["total"] = total["input"] + total["cache_read"] + total["output"]
    return total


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
