"""End-to-end health check for the DeepSeek → supervisor → Ollama chain.

The dashboard can look healthy while the judge has never been called. This
module performs the real round trip:

    ensure Ollama + model → DSH headless writes a file → machine checks →
    local Ollama judge returns JSON → activity ledger + live panel see it

It also verifies the negative path (a dead judge must be rejected) and reports
a machine-readable result so the fix loop can be automated.
"""

from __future__ import annotations

import json
import shutil
import tempfile
import time
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace

from . import activity, evidence, executor, guard, preflight
from .ollama import Judge
from .plan import Step

PANEL_URL = "http://127.0.0.1:8771"


@dataclass
class Check:
    name: str
    ok: bool
    detail: str
    elapsed_s: float = 0.0
    skipped: bool = False

    def public(self) -> dict:
        return {
            "name": self.name,
            "ok": self.ok,
            "skipped": self.skipped,
            "detail": self.detail,
            "elapsed_s": round(self.elapsed_s, 2),
        }


@dataclass
class Report:
    checks: list[Check] = field(default_factory=list)
    started_at: float = field(default_factory=time.time)

    @property
    def ok(self) -> bool:
        return all(c.ok or c.skipped for c in self.checks)

    @property
    def failed(self) -> list[Check]:
        return [c for c in self.checks if not c.ok and not c.skipped]

    def add(self, name: str, ok: bool, detail: str, elapsed_s: float = 0.0, skipped: bool = False) -> None:
        self.checks.append(Check(name, ok, detail, elapsed_s, skipped))

    def public(self) -> dict:
        return {
            "ok": self.ok,
            "started_at": self.started_at,
            "elapsed_s": round(time.time() - self.started_at, 2),
            "checks": [c.public() for c in self.checks],
            "failed": [c.name for c in self.failed],
        }


def _health_project(workspace: Path, model: str) -> SimpleNamespace:
    cfg = {
        "executor": {
            "mode": "dsh",
            "permission_mode": "workspace-write",
            "approval_policy": "never",
            "timeout_s": 180,
        },
        "judge": {"enabled": True, "model": model},
    }
    return SimpleNamespace(
        name="healthcheck",
        dir=workspace,
        workspace=workspace,
        section=lambda name: cfg.get(name, {}) or {},
        goal_text=lambda: "Health check: prove DeepSeek runs and Ollama judges it.",
    )


def _panel_check(panel_url: str, since_ts: float) -> Check:
    """Verify the live panel exposes the fresh verdict (if the panel is running).

    The panel samples at 1 Hz, so the just-written verdict may need one or two
    refresh cycles before it appears. Retry briefly instead of failing the whole
    health check on a sub-second race.
    """
    started = time.monotonic()
    stamp = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(since_ts))
    last_detail = "panel did not expose the fresh verdict"
    deadline = time.time() + 8.0
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(panel_url + "/api/live?seconds=60", timeout=5) as response:
                data = json.loads(response.read().decode("utf-8"))
        except Exception as exc:  # noqa: BLE001 - the panel is optional for the core check
            return Check(
                "panel_live", True, f"panel not running ({exc})",
                time.monotonic() - started, skipped=True,
            )
        elapsed = time.monotonic() - started
        if not data.get("ollama", {}).get("up"):
            last_detail = "panel reports Ollama down"
        else:
            events = data.get("events") or []
            fresh = [
                e for e in events
                if e.get("kind") in {"verdict", "review"} and str(e.get("ts") or "") >= stamp
            ]
            if fresh:
                return Check(
                    "panel_live", True,
                    f"panel served /api/live in {elapsed:.2f}s with {len(fresh)} fresh event(s)",
                    elapsed,
                )
            last_detail = "panel shows no fresh judge event yet"
        time.sleep(0.7)
    return Check("panel_live", False, last_detail, time.monotonic() - started)


def run(
    model: str = "qwen3:4b",
    use_dsh: bool = True,
    ensure: bool = True,
    timeout: float = 180.0,
    panel_url: str = PANEL_URL,
) -> Report:
    report = Report()
    judge_cfg = {
        "enabled": True,
        "require_model": True,
        "base_url": "http://127.0.0.1:11434",
        "model": model,
        "num_ctx": 8192,
        "num_predict": 320,
        "temperature": 0.1,
        "timeout_s": 120,
    }

    # 1. Ollama availability (optionally start it through the guard).
    started = time.monotonic()
    if ensure:
        ready = guard.ensure(model=model, timeout=30)
        detail = f"guard.ensure(model={model}) -> {'ready' if ready else 'not ready'}"
    else:
        ready, detail = Judge(judge_cfg).ping()
    report.add("ollama_ready", ready, detail, time.monotonic() - started)
    if not ready:
        return report

    # 2. The configured model really answers (not just exists).
    started = time.monotonic()
    ok, detail = Judge(judge_cfg).ping()
    report.add("judge_model", ok, detail, time.monotonic() - started)

    # 3. The exact preflight gate used by loop/run must pass.
    started = time.monotonic()
    ok, detail = preflight.check(judge_cfg, use_judge=True)
    report.add("preflight_gate", ok, detail, time.monotonic() - started)
    if not ok:
        return report

    # 4. Negative control: a dead judge must be rejected (no ledger pollution).
    started = time.monotonic()
    dead_cfg = dict(judge_cfg, base_url="http://127.0.0.1:9", timeout_s=1)
    dead_ok, dead_detail = Judge(dead_cfg).ping()
    report.add(
        "dead_judge_rejected",
        not dead_ok,
        f"ping on a dead port returned {dead_ok!r}: {dead_detail[:160]}",
        time.monotonic() - started,
    )

    workspace = Path(tempfile.mkdtemp(prefix="supervisor-health-"))
    try:
        if use_dsh:
            # 5. Real DeepSeek execution through the same headless adapter the
            #    runner uses.
            project = _health_project(workspace, model)
            prompt = (
                "Create a file named health.txt in the current directory with exactly "
                "the content CONNECTION-OK. Do not do anything else. Then reply done."
            )
            started = time.monotonic()
            result = executor.exec_dsh(project, prompt, timeout=timeout)
            elapsed = time.monotonic() - started
            file_ok = (workspace / "health.txt").is_file()
            content_ok = file_ok and (workspace / "health.txt").read_text(
                encoding="utf-8", errors="replace"
            ).strip() == "CONNECTION-OK"
            report.add(
                "dsh_executor",
                result.ok and file_ok and content_ok,
                f"exit={result.exit_code} file={file_ok} content={content_ok} "
                f"error={result.error or '-'}",
                elapsed,
            )
        else:
            (workspace / "health.txt").write_text("CONNECTION-OK", encoding="utf-8")
            report.add("dsh_executor", True, "skipped (--no-dsh)", 0.0, skipped=True)

        # 6. Machine checks, exactly like a real step.
        step = Step(
            id="h1",
            title="healthcheck",
            instruction="prove DSH → supervisor → Ollama",
            acceptance=["health.txt exists", "health.txt contains CONNECTION-OK"],
            checks=[
                {"type": "file_exists", "name": "health.txt", "path": "health.txt"},
                {"type": "file_contains", "name": "CONNECTION-OK", "path": "health.txt", "pattern": "CONNECTION-OK"},
            ],
        )
        started = time.monotonic()
        checks = evidence.run_checks(workspace, step, {})
        machine_ok = bool(checks) and all(c["ok"] for c in checks)
        report.add(
            "machine_checks",
            machine_ok,
            "; ".join(f"{c['name']}={'PASS' if c['ok'] else 'FAIL'}" for c in checks),
            time.monotonic() - started,
        )

        # 7. The real judge call. A valid pass/fail JSON (or an explicit refusal)
        #    proves the model is doing the audit, not just answering ping.
        started = time.monotonic()
        digest = evidence.build_digest(
            "Health check: prove DeepSeek runs and Ollama judges it.",
            step,
            SimpleNamespace(
                ok=result.ok if use_dsh else True,
                exit_code=result.exit_code if use_dsh else 0,
                output=result.output if use_dsh else "health check",
                duration_s=0.0,
                mode="dsh" if use_dsh else "script",
                error="",
            ),
            checks,
            ["health.txt"],
            "",
            inventory=evidence.workspace_inventory(workspace),
        )
        verdict = Judge(judge_cfg).verdict(digest)
        elapsed = time.monotonic() - started
        judge_ok = "error" not in verdict and verdict.get("verdict") in {"pass", "fail"}
        report.add(
            "ollama_verdict",
            judge_ok,
            f"verdict={verdict.get('verdict')} confidence={verdict.get('confidence')} "
            f"reason={str(verdict.get('reason') or verdict.get('error') or '')[:160]}",
            elapsed,
        )

        # 8. The judge call must be in the activity ledger (the panel's input).
        started = time.monotonic()
        events = activity.recent(20)
        # activity.recent has no epoch field; compare the ledger's wall-clock text.
        stamp = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(report.started_at))
        fresh = [e for e in events if e.get("kind") in {"verdict", "review"} and str(e.get("ts") or "") >= stamp]
        report.add(
            "activity_ledger",
            bool(fresh),
            f"{len(fresh)} fresh judge event(s); last={events[-1].get('ts') if events else '-'}",
            time.monotonic() - started,
        )

        # 9. The live panel, when running.
        report.checks.append(_panel_check(panel_url, report.started_at))
    finally:
        shutil.rmtree(workspace, ignore_errors=True)
    return report


def render(report: Report) -> str:
    lines = ["", "=" * 62, "  سلامت اتصال DeepSeek → ناظر → Ollama", "=" * 62]
    for check in report.checks:
        mark = "SKIP" if check.skipped else ("OK  " if check.ok else "FAIL")
        lines.append(f"[{mark}] {check.name:<22} {check.elapsed_s:6.2f}s  {check.detail}")
    lines.append("-" * 62)
    lines.append("نتیجه: " + ("سالم — کل زنجیره کار می‌کند." if report.ok else "ناسالم — موارد بالا را رفع کن."))
    return "\n".join(lines)
