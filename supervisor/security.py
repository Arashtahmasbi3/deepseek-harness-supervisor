"""Allowlist command execution, secret scrubbing and workspace boundaries.

This is the shell/command side of the security boundary. The DSH Producer also
runs inside DSH's own `workspace-write` sandbox (verified from the `sandbox/mode`
session event); this module covers commands the Supervisor, Verifier and
TestOrchestrator start themselves.
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import signal
import subprocess
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

DEFAULT_ALLOW = {
    "python", "python.exe", "python3", "python3.exe", "py", "pytest",
    "node", "npm", "npm.cmd", "npx", "npx.cmd", "git", "git.exe",
    "ruff", "mypy", "bandit", "pip", "pip.exe", "pip3", "pip3.exe",
    "go", "go.exe", "cargo", "cargo.exe", "dotnet", "dotnet.exe",
    "java", "mvn", "gradle", "make", "cmake", "unittest", "true",
}
SAFE_ENV = {
    "PATH", "PATHEXT", "SystemRoot", "SYSTEMROOT", "WINDIR", "ComSpec",
    "TEMP", "TMP", "HOME", "USERPROFILE", "LANG", "LC_ALL",
    "PYTHONPATH", "PYTHONIOENCODING", "PYTHONDONTWRITEBYTECODE",
    "NODE_PATH", "NODE_OPTIONS", "npm_config_cache",
    "DEEPSEEK_BASE_URL", "DSH_HOME", "DSH_PROFILE",
    "DSH_INSTALL_DIR", "DSH_NODE_EXECUTABLE", "DSH_EXE", "DSH_PERMISSION_MODE",
    "SUPERVISOR_ATTEMPT",
    "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY",
}
SENSITIVE_NAMES = {
    ".env", ".env.local", ".env.production", "id_rsa", "id_ed25519",
    "credentials", "credentials.json", "secrets", "secrets.json",
    ".git-credentials", ".npmrc", ".pypirc", "production", "prod",
}
SENSITIVE_SUFFIXES = (".pem", ".key", ".p12", ".pfx")
FORBIDDEN_SUBSTRINGS = (
    "git push", "git merge", "gh pr merge", "npm publish", "twine upload",
    "kubectl apply", "terraform apply", "docker push", "deploy production",
)
SHELL_META = set("&|;<>`\n")


class CommandDenied(RuntimeError):
    pass


@dataclass
class Limits:
    timeout_s: float = 300.0
    max_memory_mb: int = 2048
    max_cpu_s: float = 300.0
    max_processes: int = 16


@dataclass
class RunResult:
    ok: bool
    exit_code: int
    output: str = ""
    duration_s: float = 0.0
    command: str = ""
    error: str = ""
    timed_out: bool = False
    denied: bool = False


def scrub_env(env: dict | None = None, extra: dict | None = None,
              *, allow_secret: bool = False) -> dict:
    source = env if env is not None else os.environ
    clean = {key: value for key, value in source.items() if key in SAFE_ENV}
    # Do not let a generic token leak into a test/producer subprocess. Only the
    # DSH transport may explicitly receive the model credential.
    for key in list(clean):
        upper = key.upper()
        if any(token in upper for token in ("TOKEN", "SECRET", "PASSWORD", "PRIVATE_KEY")):
            clean.pop(key, None)
    if allow_secret and "DEEPSEEK_API_KEY" in source:
        clean["DEEPSEEK_API_KEY"] = source["DEEPSEEK_API_KEY"]
    if extra:
        clean.update({key: str(value) for key, value in extra.items() if key in SAFE_ENV})
    clean.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    return clean


def is_sensitive(path: str | Path) -> bool:
    name = Path(path).name.lower()
    return name in SENSITIVE_NAMES or name.endswith(SENSITIVE_SUFFIXES)


def ensure_inside(workspace: Path, path: str | Path) -> Path:
    workspace = Path(workspace).resolve()
    target = (workspace / path).resolve() if not Path(path).is_absolute() else Path(path).resolve()
    try:
        target.relative_to(workspace)
    except ValueError as exc:
        raise CommandDenied(f"path escapes workspace: {path}") from exc
    if is_sensitive(target):
        raise CommandDenied(f"sensitive path is protected: {path}")
    return target


def _split_windows_command(text: str) -> list[str]:
    """MSVCRT-ish splitter: only double quotes group; single quotes are literal."""
    args: list[str] = []
    buf: list[str] = []
    quoted = False
    index = 0
    while index < len(text):
        char = text[index]
        if char == '"':
            if quoted and index + 1 < len(text) and text[index + 1] == '"':
                buf.append('"')
                index += 2
                continue
            quoted = not quoted
            index += 1
            continue
        if char in " \t" and not quoted:
            if buf:
                args.append("".join(buf))
                buf = []
            index += 1
            continue
        buf.append(char)
        index += 1
    if buf:
        args.append("".join(buf))
    return args


def _shell_metachar(text: str) -> str:
    quote = ""
    escaped = False
    for char in text:
        if escaped:
            escaped = False
            continue
        if char == "\\" and quote != "'":
            escaped = True
            continue
        if quote:
            if char == quote:
                quote = ""
            continue
        if char in {"'", '"'}:
            quote = char
            continue
        if char in ";&|<>`\n":
            return char
    return ""


def validate_command(command: str, *, allowlist: set[str] | None = None,
                     allow_shell: bool = False) -> list[str]:
    text = str(command or "").strip()
    if not text:
        raise CommandDenied("empty command")
    lower = text.lower()
    for forbidden in FORBIDDEN_SUBSTRINGS:
        if forbidden in lower:
            raise CommandDenied(f"forbidden operation: {forbidden}")
    try:
        argv = _split_windows_command(text) if os.name == "nt" else shlex.split(text, posix=True)
    except ValueError as exc:
        raise CommandDenied(f"cannot parse command: {exc}") from exc
    if not argv:
        raise CommandDenied("empty argv")
    if not allow_shell and _shell_metachar(text):
        raise CommandDenied("shell chaining/redirection is not allowed")
    first = argv[0].strip('"').strip("'")
    executable = Path(first).name.lower()
    allowed = {item.lower() for item in (allowlist or DEFAULT_ALLOW)}
    if executable not in allowed:
        raise CommandDenied(f"command is not in allowlist: {executable}")
    if executable in {"git", "git.exe"}:
        sub = ""
        value_options = {"-C", "-c", "--git-dir", "--work-tree", "--namespace"}
        index = 1
        while index < len(argv):
            arg = str(argv[index])
            if arg in value_options:
                index += 2
                continue
            if arg.startswith("-"):
                index += 1
                continue
            sub = arg.lower()
            break
        if sub in {"push", "merge", "reset"}:
            raise CommandDenied(f"git {sub} is forbidden without explicit release approval")
    return [str(item).strip('"') for item in argv]


def _kill_tree(proc: subprocess.Popen) -> None:
    try:
        import psutil
        parent = psutil.Process(proc.pid)
        for child in parent.children(recursive=True):
            try:
                child.kill()
            except Exception:  # noqa: BLE001
                pass
        parent.kill()
    except Exception:  # noqa: BLE001
        try:
            if os.name == "nt":
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                               capture_output=True, timeout=10)
            else:
                proc.kill()
        except Exception:  # noqa: BLE001
            pass


def log_event(path: Path, event: dict) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps({"ts": datetime.now().astimezone().isoformat(timespec="seconds"),
                                     **event}, ensure_ascii=False) + "\n")
    except OSError:
        pass


def run_command(
    command: str,
    *,
    cwd: Path,
    role: str = "producer",
    task_id: str = "",
    revision: str = "",
    timeout: float = 300.0,
    allowlist: set[str] | None = None,
    allow_shell: bool = False,
    env: dict | None = None,
    log_path: Path | None = None,
    limits: Limits | None = None,
    network: bool = False,
) -> RunResult:
    limits = limits or Limits(timeout_s=timeout)
    started = time.monotonic()
    try:
        argv = validate_command(command, allowlist=allowlist, allow_shell=allow_shell)
    except CommandDenied as exc:
        log_event(log_path or Path("logs") / "commands.jsonl", {
            "role": role, "task": task_id, "revision": revision,
            "command": command, "cwd": str(cwd), "status": "denied", "error": str(exc),
        })
        return RunResult(False, -1, command=command, error=str(exc), denied=True,
                         duration_s=round(time.monotonic() - started, 3))
    clean_env = scrub_env(env)
    if not network:
        dead = "http://127.0.0.1:9/"
        for key in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
            clean_env[key] = dead
        clean_env["NO_PROXY"] = ""
        clean_env["no_proxy"] = ""
    try:
        proc = subprocess.Popen(
            argv, cwd=str(cwd), shell=False, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
            env=clean_env,
        )
        try:
            stdout, stderr = proc.communicate(timeout=max(1.0, float(limits.timeout_s)))
            exit_code = int(proc.returncode or 0)
            timed_out = False
        except subprocess.TimeoutExpired:
            _kill_tree(proc)
            stdout, stderr = proc.communicate(errors="replace")
            exit_code = -1
            timed_out = True
    except OSError as exc:
        log_event(log_path or Path("logs") / "commands.jsonl", {
            "role": role, "task": task_id, "revision": revision,
            "command": command, "cwd": str(cwd), "status": "error", "error": str(exc),
        })
        return RunResult(False, -1, command=command, error=str(exc),
                         duration_s=round(time.monotonic() - started, 3))
    output = (stdout or "") + "\n" + (stderr or "")
    ok = exit_code == 0 and not timed_out
    result = RunResult(ok, exit_code, output=output, command=command,
                       duration_s=round(time.monotonic() - started, 3),
                       error="timeout" if timed_out else "", timed_out=timed_out)
    log_event(log_path or Path("logs") / "commands.jsonl", {
        "role": role, "task": task_id, "revision": revision,
        "command": command, "cwd": str(cwd), "exit_code": exit_code,
        "duration_s": result.duration_s, "status": "ok" if ok else "failed",
        "timed_out": timed_out,
    })
    return result


def audit_file(path: Path, *, action: str, role: str, task_id: str = "",
               revision: str = "", log_path: Path | None = None) -> None:
    log_event(log_path or Path("logs") / "files.jsonl", {
        "role": role, "task": task_id, "revision": revision,
        "action": action, "path": str(path),
    })


def isolated_copy(project, dest: Path, *, include_git: bool = False) -> Path:
    """Copy only workspace content, excluding secrets and heavy/cache dirs."""
    source = Path(project.workspace)
    if dest.exists():
        shutil.rmtree(dest, ignore_errors=True)
    dest.mkdir(parents=True)
    for item in source.rglob("*"):
        try:
            relative = item.relative_to(source)
        except ValueError:
            continue
        parts = relative.parts
        if any(part in {"__pycache__", ".pytest_cache", ".mypy_cache", "node_modules",
                        ".git"} for part in parts):
            continue
        if is_sensitive(item):
            continue
        target = dest / relative
        if item.is_dir():
            target.mkdir(parents=True, exist_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, target)
    return dest
