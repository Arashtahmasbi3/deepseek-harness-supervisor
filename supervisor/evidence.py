"""Machine checks, git evidence and the digest handed to the judge."""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

from . import sandbox, security


def _run(cmd, cwd: Path, timeout: float = 120, shell: bool = False):
    env = dict(os.environ)
    env.setdefault("PYTHONIOENCODING", "utf-8")
    return subprocess.run(
        cmd,
        cwd=str(cwd),
        shell=shell,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        env=env,
    )


def git(ws: Path, *args: str, timeout: float = 120):
    return _run(["git", *args], ws, timeout=timeout)


def ensure_repo(ws: Path, cfg: dict) -> tuple[bool, str]:
    ws.mkdir(parents=True, exist_ok=True)
    # A workspace must have its OWN repository. Checking "is inside a work tree"
    # is wrong: a workspace sitting inside the supervisor checkout would reuse
    # that repo and leak every step commit (and git_scope) into it.
    if (ws / ".git").exists():
        return True, "git repository ready"
    init = git(ws, "init")
    if init.returncode != 0:
        return False, init.stderr.strip() or "git init failed"
    git(ws, "config", "user.name", cfg.get("user_name") or "supervisor")
    git(ws, "config", "user.email", cfg.get("user_email") or "supervisor@local")
    ignore = ws / ".gitignore"
    if not ignore.exists():
        ignore.write_text("__pycache__/\n.pytest_cache/\n*.pyc\n", encoding="utf-8")
    git(ws, "add", "-A")
    git(ws, "commit", "-m", "chore: workspace init")
    return True, "initialized git repository"


def head(ws: Path) -> str:
    result = git(ws, "rev-parse", "--short", "HEAD")
    return result.stdout.strip() if result.returncode == 0 else ""


def changed_files(ws: Path) -> list[str]:
    result = git(ws, "-c", "core.quotepath=false", "status", "--porcelain")
    files: list[str] = []
    for line in result.stdout.splitlines():
        if not line.strip():
            continue
        path = line[3:].strip()
        if " -> " in path:
            path = path.split(" -> ", 1)[1]
        files.append(path.strip('"'))
    return files


def diff_stat(ws: Path) -> str:
    # Read-only: never stage. Staging mutates the index, which must not happen
    # in a dry run or while merely building the judge's evidence.
    result = git(ws, "diff", "--stat")
    return result.stdout.strip()


def commit_step(ws: Path, message: str) -> str | None:
    changed = changed_files(ws)
    git(ws, "add", "-A")
    result = git(ws, "commit", "-m", message, "--allow-empty")
    if result.returncode != 0:
        return None
    for path in changed:
        security.audit_file(ws / path, action="commit", role="producer")
    return head(ws)


def _inside(ws: Path, relative: str) -> Path | None:
    candidate = (ws / relative).resolve()
    try:
        candidate.relative_to(ws.resolve())
    except ValueError:
        return None
    if security.is_sensitive(candidate):
        return None
    return candidate


# Conservative guardrail for planner-generated command checks. This is a
# heuristic blocklist, NOT a sandbox: it only stops obviously catastrophic
# commands; checks still run with the user's own privileges via shell=True.
# Whole-token regexes avoid false positives like the word "shutdown" in a comment.
DANGEROUS_PATTERNS = (
    r"\brm\s+-rf\b", r"\brm\s+-fr\b", r"\brm\s+-r\s+/",
    r"\bformat\s+[a-z]:", r"(?:^|[;&|]\s*)shutdown\b", r"(?:^|[;&|]\s*)reboot\b",
    r"\bdel\s+/[sq]\b", r"\brd\s+/[sq]\b", r"\bmkfs",
    r"\bdd\s+if=/dev/zero", r">\s*/dev/sd", r"\b:\(\)\s*\{",
    r"\bcurl\b[^\n|]*\|\s*(ba)?sh\b", r"\bwget\b[^\n|]*\|\s*(ba)?sh\b",
    r"remove-item\s+-recurse", r"set-executionpolicy",
)


def blocked_command(command: str) -> str:
    lowered = command.lower()
    for pattern in DANGEROUS_PATTERNS:
        if re.search(pattern, lowered):
            return pattern
    return ""


def _fill(text: str, values: dict | None) -> str:
    if not values:
        return text
    for key, value in values.items():
        text = text.replace(key, value)
    return text


def allow_check_children(project) -> bool:
    """Explicit project opt-in for check commands that need child processes."""
    try:
        return bool((project.section("quality") or {}).get("allow_check_children", False))
    except Exception:  # noqa: BLE001 - absent config stays fail-closed
        return False


def run_check(ws: Path, check: dict, values: dict | None = None,
              allow_children: bool = False) -> dict:
    kind = check.get("type")
    label = check.get("name") or kind or "check"
    try:
        if kind == "file_exists":
            target = _inside(ws, str(check.get("path", "")))
            if target is None:
                return {"name": label, "ok": False, "detail": "path escapes workspace"}
            ok = target.is_file()
            return {"name": label, "ok": ok, "detail": f"{check.get('path')} {'exists' if ok else 'missing'}"}

        if kind == "file_contains":
            target = _inside(ws, str(check.get("path", "")))
            if target is None:
                return {"name": label, "ok": False, "detail": "path escapes workspace"}
            if not target.is_file():
                return {"name": label, "ok": False, "detail": f"{check.get('path')} missing"}
            text = target.read_text(encoding="utf-8", errors="replace")
            pattern = str(check.get("pattern") or "")
            ok = bool(re.search(pattern, text, re.IGNORECASE | re.MULTILINE)) if pattern else bool(text.strip())
            return {
                "name": label,
                "ok": ok,
                "detail": f"pattern {pattern!r} {'found' if ok else 'not found'} in {check.get('path')}",
            }

        if kind == "command":
            command = _fill(str(check.get("run") or ""), values)
            blocked = blocked_command(command)
            if blocked:
                return {"name": label, "ok": False, "detail": f"command blocked by policy ({blocked}): {command[:120]}"}
            expect = int(check.get("expect_exit", 0))
            timeout = float(check.get("timeout_s", 300))
            result = sandbox.run(command, ws, timeout=timeout,
                                 allow_children=allow_children)
            tail = (result.stdout + "\n" + result.stderr).strip().splitlines()[-6:]
            combined = (result.stdout or "") + "\n" + (result.stderr or "")
            hint = ""
            if result.returncode != 0 and (
                "WinError 1816" in combined or "Not enough quota" in combined
            ):
                if allow_children:
                    hint = " [hint: check child-process budget (64) exhausted]"
                else:
                    hint = (
                        " [hint: child process blocked by check sandbox; "
                        "for a trusted local CLI project set "
                        "quality.allow_check_children=true in config.json]"
                    )
            ok = result.returncode == expect
            return {
                "name": label,
                "ok": ok,
                "detail": f"`{command}` exit={result.returncode} (expected {expect}); {' | '.join(tail)[:400]}{hint}",
            }

        if kind == "git_scope":
            allow = [str(p) for p in (check.get("allow") or [])]
            files = changed_files(ws)
            bad = [f for f in files if not any(_glob_match(f, pattern) for pattern in allow)]
            ok = not bad
            return {
                "name": label,
                "ok": ok,
                "detail": "all changes inside scope" if ok else "out of scope: " + ", ".join(bad[:6]),
            }
    except subprocess.TimeoutExpired:
        return {"name": label, "ok": False, "detail": "check timed out"}
    except Exception as exc:  # noqa: BLE001
        return {"name": label, "ok": False, "detail": f"check error: {exc}"}
    return {"name": label, "ok": False, "detail": f"unsupported check type {kind!r}"}


def _glob_match(path: str, pattern: str) -> bool:
    import fnmatch

    return fnmatch.fnmatch(path.replace("\\", "/"), pattern)


def run_checks(ws: Path, step, values: dict | None = None,
               allow_children: bool = False) -> list[dict]:
    return [run_check(ws, check, values, allow_children=allow_children)
            for check in (step.checks or [])]


def file_previews(ws: Path, files: list[str], per_file: int = 420, total: int = 1300) -> str:
    out: list[str] = []
    for name in files[:6]:
        target = _inside(ws, name)
        if target is None or not target.is_file():
            continue
        try:
            if target.stat().st_size > 200_000:
                out.append(f"--- {name} (large file, skipped)")
                continue
            text = target.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        snippet = "\n".join(text.splitlines()[:20])[:per_file]
        out.append(f"--- {name}\n{snippet}")
    return "\n".join(out)[:total]


def file_structure(ws: Path, files: list[str], total: int = 900) -> str:
    """List classes/functions per changed Python file.

    Previews are capped at 20 lines, so a judge could claim a test file has no
    tests even when it does. A structural listing removes that blind spot.
    """
    out: list[str] = []
    for name in files[:6]:
        target = _inside(ws, name)
        if target is None or not target.is_file() or target.suffix != ".py":
            continue
        try:
            text = target.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        classes = re.findall(r"^\s*class\s+([A-Za-z_]\w*)", text, re.MULTILINE)
        funcs = re.findall(r"^\s*def\s+([A-Za-z_]\w*)", text, re.MULTILINE)
        tests = [f for f in funcs if f.startswith("test_")]
        parts = [f"{name}: classes={classes[:8]}"]
        parts.append(f"  defs={funcs[:14]}")
        if tests:
            parts.append(f"  test_methods={len(tests)}")
        out.append("\n".join(parts))
    return "\n".join(out)[:total]


def workspace_inventory(ws: Path, total: int = 900) -> str:
    """List the artifact files so a judge cannot claim they are missing."""
    out: list[str] = []
    try:
        entries = sorted(
            (p for p in ws.iterdir() if p.is_file() and not p.name.startswith(".")),
            key=lambda p: p.stat().st_size,
            reverse=True,
        )
    except OSError:
        return ""
    for path in entries[:12]:
        try:
            out.append(f"- {path.name} ({path.stat().st_size:,} bytes)")
        except OSError:
            continue
    return "\n".join(out)[:total]


def build_digest(
    goal: str,
    step,
    exec_result,
    checks: list[dict],
    files: list[str],
    stats: str,
    previews: str = "",
    rules: str = "",
    structure: str = "",
    inventory: str = "",
    limit: int = 3600,
) -> str:
    lines: list[str] = []
    lines.append("PROJECT GOAL: " + " ".join(goal.split())[:400])
    if rules:
        lines.append("PROJECT RULES (master prompt, excerpt): " + " ".join(rules.split())[:500])
    lines.append("")
    lines.append(f"STEP {step.id}: {step.title}")
    lines.append("INSTRUCTION: " + " ".join(step.instruction.split())[:600])
    lines.append("ACCEPTANCE CRITERIA:")
    for item in step.acceptance:
        lines.append(f"- {item}")
    lines.append("")
    lines.append(
        f"EXECUTOR: mode={exec_result.mode} exit={exec_result.exit_code} "
        f"duration={exec_result.duration_s:.1f}s ok={exec_result.ok}"
    )
    lines.append("CHANGED FILES: " + (", ".join(files[:20]) if files else "(none)"))
    if inventory:
        lines.append("")
        lines.append("WORKSPACE ARTIFACTS (these files exist right now):")
        lines.append(inventory)
    facts = []
    for check in checks:
        for token in str(check.get("detail") or "").splitlines():
            token = token.strip()
            if token.startswith("FACT:"):
                facts.append("- " + token[5:].strip())
    if facts:
        lines.append("")
        lines.append("VERIFIED FACTS (computed by code, authoritative — do not recount):")
        lines.extend(facts[:12])
    if stats:
        lines.append("DIFF STAT:")
        lines.extend(stats.splitlines()[:12])
    lines.append("")
    lines.append("MACHINE CHECKS (already executed deterministically):")
    for check in checks:
        mark = "PASS" if check["ok"] else "FAIL"
        lines.append(f"[{mark}] {check['name']}: {check['detail'][:400]}")
    if not checks:
        lines.append("(this step declares no machine checks)")
    if previews:
        lines.append("")
        lines.append("CHANGED FILE PREVIEWS:")
        lines.append(previews)
    if structure:
        lines.append("")
        lines.append("CHANGED FILE STRUCTURE (authoritative; previews may be truncated):")
        lines.append(structure)
    output = " ".join((exec_result.output or "").split())
    if output:
        lines.append("")
        lines.append("EXECUTOR OUTPUT (tail):")
        lines.append(output[-1200:])
    digest = "\n".join(lines)
    return digest[:limit]
