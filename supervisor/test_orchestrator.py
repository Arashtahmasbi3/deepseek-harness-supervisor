"""TestOrchestrator: task-aware quality suites with reproducible evidence."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from . import evidence
from .test_profiles import affected_suites, profile_for


def _iso(ts: float | None = None) -> str:
    return datetime.fromtimestamp(ts if ts is not None else time.time()).astimezone().isoformat(timespec="seconds")


def _noise(path: str) -> bool:
    parts = Path(path).parts
    return any(part in {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache",
                        "node_modules", ".git", "test-runs"} for part in parts) or path.endswith(".pyc")


def _hash(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()[:20]
    except OSError:
        return ""


class TestOrchestrator:
    def __init__(self, project, step=None, *, root: Path | None = None, role: str = "tester"):
        self.project = project
        self.step = step
        self.role = role
        self.root = Path(root) if root else Path(__file__).resolve().parents[1]
        self.workspace = Path(project.workspace)
        self.state = Path(project.state_dir)
        self.runs_dir = self.state / "test-runs"
        self.baselines = self.runs_dir / "baselines"
        self.config = project.section("tests") if hasattr(project, "section") else {}
        self.timeout = float(self.config.get("timeout_s") or 300)

    # ---------- selection ----------
    def changed_files(self) -> list[str]:
        return [path for path in evidence.changed_files(self.workspace) if not _noise(path)]

    def select(self, *, files: list[str] | None = None, regression: bool = True) -> dict:
        files = list(files if files is not None else self.changed_files())
        profile = profile_for(self.project)
        suites = affected_suites(self.step, files, profile, regression=regression)
        browser = self.config.get("browser") or {}
        if browser.get("url") and any(item["suite"] in {"ui", "visual", "browser"} for item in suites):
            if not any(item["suite"] == "browser" for item in suites):
                suites.append({"suite": "browser", "reason": "browser config + UI change",
                               "commands": list((profile.get("commands") or {}).get("browser") or []),
                               "required": False})
        return {"profile": profile, "files": files, "suites": suites}

    # ---------- execution ----------
    def _env(self) -> dict:
        env = os.environ.copy()
        env.setdefault("PYTHONDONTWRITEBYTECODE", "1")
        return env

    def _run_command(self, suite: str, command: str, run_dir: Path, index: int,
                     workspace: Path | None = None) -> dict:
        from . import security
        command = command.replace("{PY}", sys.executable)
        cwd = Path(workspace) if workspace else self.workspace
        started = time.monotonic()
        log = run_dir / f"{suite}-{index}.log"
        result = security.run_command(
            command, cwd=cwd, role=self.role, timeout=self.timeout,
            env=self._env(), log_path=self.root / "logs" / "commands.jsonl",
            network=bool(self.config.get("allow_network", False)),
        )
        output = result.output
        if result.denied:
            status = "skip"
            error = result.error
        elif result.timed_out or result.error:
            status = "error"
            error = result.error
        else:
            status = "pass" if result.ok else "fail"
            error = ""
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(output[-100000:], encoding="utf-8")
        return {
            "suite": suite, "command": command, "status": status,
            "exit_code": result.exit_code, "duration_s": round(time.monotonic() - started, 3),
            "output": output[-12000:], "log": str(log), "error": error,
            "denied": bool(result.denied),
        }

    def _browser(self, run_dir: Path, spec: dict) -> dict:
        url = str(spec.get("url") or "").strip()
        if not url:
            return {"suite": "browser", "status": "skip", "command": "playwright",
                    "reason": "tests.browser.url is not configured", "required": False}
        probe = Path(__file__).with_name("browser_probe.js")
        node = shutil.which("node")
        if not node or not probe.is_file():
            return {"suite": "browser", "status": "skip", "command": "playwright",
                    "reason": "node/playwright probe unavailable", "required": False}
        name = str(spec.get("name") or (self.step.id if self.step else "page"))
        screenshot = run_dir / "screenshots" / f"{name}.png"
        video = run_dir / "videos" / f"{name}.webm"
        video.parent.mkdir(parents=True, exist_ok=True)
        screenshot.parent.mkdir(parents=True, exist_ok=True)
        probe_spec = {
            "root": str(self.root), "url": url, "screenshot": str(screenshot),
            "video": str(video) if spec.get("video", True) else "",
            "video_dir": str(video.parent),
            "timeout_ms": int(spec.get("timeout_ms") or 30000),
            "wait_ms": int(spec.get("wait_ms") or 0),
            "viewport": spec.get("viewport") or {"width": 1440, "height": 900},
            "channel": spec.get("channel") or "msedge",
        }
        spec_file = run_dir / "browser-spec.json"
        started = time.monotonic()

        def invoke(with_video: bool) -> tuple[dict, str]:
            probe_spec["video"] = str(video) if with_video else ""
            spec_file.write_text(json.dumps(probe_spec, ensure_ascii=False), encoding="utf-8")
            done = subprocess.run([node, str(probe), str(spec_file)], cwd=str(self.root),
                                  capture_output=True, text=True, encoding="utf-8",
                                  errors="replace", timeout=min(120, self.timeout))
            raw = (done.stdout or "").strip().splitlines()
            parsed = json.loads(raw[-1]) if raw else {"ok": False, "error": "no output"}
            return parsed, (done.stdout or "") + "\n" + (done.stderr or "")

        try:
            result, log_text = invoke(bool(spec.get("video", True)))
            video_error = ""
            if not result.get("ok") and spec.get("video", True) and "ffmpeg" in str(
                result.get("error") or ""
            ).lower():
                # Screenshot/console evidence is still valuable when the
                # optional video encoder (ffmpeg) is not installed.
                video_error = str(result.get("error"))[:1000]
                result, log_text = invoke(False)
                if result.get("ok"):
                    result["video_error"] = "video disabled: ffmpeg is not installed"
            status = "pass" if result.get("ok") and not result.get("console_errors") \
                and not result.get("page_errors") and not result.get("http_errors") else "fail"
            side_effects = result.get("console_errors") or result.get("page_errors") or result.get("http_errors")
            if status == "fail":
                side_effects = side_effects or [result.get("error") or "browser probe failed"]
            result["suite"] = "browser"
            result["status"] = status
            result["command"] = f"node {probe.name}"
            result["duration_s"] = round(time.monotonic() - started, 3)
            result["log"] = str(run_dir / "browser.log")
            if video_error:
                result["video_skipped_reason"] = video_error
            (run_dir / "browser.log").write_text(log_text, encoding="utf-8")
            result["side_effects"] = side_effects
            return result
        except (OSError, subprocess.TimeoutExpired, ValueError) as exc:
            return {"suite": "browser", "status": "error", "command": f"node {probe.name}",
                    "error": f"{type(exc).__name__}: {exc}", "required": False}

    def _visual(self, run_dir: Path, browser: dict, spec: dict) -> dict:
        screenshot = Path(browser.get("screenshot") or "")
        if not screenshot.is_file():
            return {"suite": "visual", "status": "skip", "reason": "no screenshot",
                    "required": False}
        name = str(spec.get("name") or (self.step.id if self.step else "page"))
        self.baselines.mkdir(parents=True, exist_ok=True)
        baseline = self.baselines / f"{name}.png"
        actual_hash = _hash(screenshot)
        if not baseline.is_file():
            shutil.copy2(screenshot, baseline)
            return {"suite": "visual", "status": "baseline-created", "required": True,
                    "screenshot": str(screenshot), "baseline": str(baseline),
                    "hash": actual_hash, "reason": "no previous baseline; baseline captured"}
        expected = _hash(baseline)
        if expected == actual_hash:
            return {"suite": "visual", "status": "pass", "required": True,
                    "screenshot": str(screenshot), "baseline": str(baseline), "hash": actual_hash}
        diff = run_dir / "screenshots" / f"{name}-actual.png"
        diff.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(screenshot, diff)
        return {"suite": "visual", "status": "fail", "required": True,
                "screenshot": str(diff), "baseline": str(baseline),
                "expected_hash": expected, "actual_hash": actual_hash,
                "reason": "visual regression: screenshot hash differs from baseline"}

    def run(self, *, files: list[str] | None = None, regression: bool = True,
            suites: list[str] | None = None) -> dict:
        selection = self.select(files=files, regression=regression)
        run_id = "test-" + datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + hashlib.sha256(
            str(time.time_ns()).encode()).hexdigest()[:6]
        run_dir = self.runs_dir / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        results: list[dict] = []
        browser_result: dict | None = None
        browser_added = False
        browser_spec = dict(self.config.get("browser") or {})
        run_workspace = self.workspace
        if self.config.get("isolated", False):
            from . import security
            copy_dir = run_dir / "workspace"
            try:
                security.isolated_copy(self.project, copy_dir)
                run_workspace = copy_dir
            except OSError:
                run_workspace = self.workspace
        for item in selection["suites"]:
            suite = item["suite"]
            if suites and suite not in suites and "browser" not in suites:
                continue
            if suite in {"browser", "visual"} and browser_result is not None:
                if suite == "browser" and not browser_added:
                    results.append(browser_result)
                    browser_added = True
                elif suite == "visual":
                    results.append(self._visual(run_dir, browser_result, browser_spec))
                continue
            if suite in {"browser", "visual"}:
                if browser_spec.get("url"):
                    browser_result = self._browser(run_dir, browser_spec)
                    browser_result["reason"] = item.get("reason") or "UI/browser selection"
                    browser_result["required"] = bool(item.get("required"))
                    results.append(browser_result)
                    browser_added = True
                    if suite == "visual":
                        results.append(self._visual(run_dir, browser_result, browser_spec))
                else:
                    results.append({"suite": suite, "status": "skip",
                                    "reason": "no tests.browser.url", "required": False})
                continue
            if suite in {"performance", "load"} and not self.config.get("allow_load", False):
                results.append({
                    "suite": suite, "status": "skip", "required": False,
                    "reason": "performance/load requires tests.allow_load=true (right environment)",
                })
                continue
            commands = item.get("commands") or []
            if not commands:
                results.append({
                    "suite": suite, "status": "skip", "command": "",
                    "reason": "no command configured for this profile/suite",
                    "required": bool(item.get("required")),
                })
                continue
            for index, command in enumerate(commands, 1):
                result = self._run_command(suite, command, run_dir, index,
                                           workspace=run_workspace)
                result["reason"] = item.get("reason") or "selected"
                result["required"] = bool(item.get("required"))
                results.append(result)
        required_failed = [r for r in results if r.get("required")
                           and r.get("status") in {"fail", "error", "skip"}]
        failed = [r for r in results if r.get("status") in {"fail", "error"}]
        skipped = [r for r in results if r.get("status") == "skip"]
        passed = [r for r in results if r.get("status") in {"pass", "baseline-created"}]
        if suites:
            missing = [name for name in suites if not any(r.get("suite") == name for r in results)]
            for name in missing:
                results.append({"suite": name, "status": "skip", "reason": "requested suite not selected",
                                "required": False})
        report = {
            "run_id": run_id,
            "created_at": _iso(),
            "project": self.project.name,
            "step": getattr(self.step, "id", None),
            "profile": selection["profile"].get("profile"),
            "files": selection["files"],
            "selection": selection["suites"],
            "environment": {
                "python": sys.version.split()[0],
                "platform": platform.platform(),
                "cwd": str(self.workspace),
                "git_head": self._git("rev-parse", "HEAD"),
                "git_status": self._git("status", "--porcelain")[:4000],
            },
            "results": results,
            "summary": {
                "passed": len(passed), "failed": len(failed), "skipped": len(skipped),
                "required_failed": len(required_failed),
                "ok": not required_failed and not failed,
            },
            "ok": not required_failed and not failed,
            "artifacts": {
                "run_dir": str(run_dir),
                "screenshots": [str(run_dir / "screenshots")],
                "videos": [str(run_dir / "videos")],
            },
        }
        (run_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                             encoding="utf-8")
        (run_dir / "report.md").write_text(self.render(report), encoding="utf-8")
        report["report_json"] = str(run_dir / "report.json")
        report["report_md"] = str(run_dir / "report.md")
        return report

    def _git(self, *args) -> str:
        try:
            done = subprocess.run(["git", *args], cwd=str(self.workspace), capture_output=True,
                                  text=True, encoding="utf-8", errors="replace", timeout=20)
            return (done.stdout or "").strip()
        except (OSError, subprocess.SubprocessError):
            return ""

    def render(self, report: dict) -> str:
        lines = [
            f"# Test Report — {report['project']} / {report.get('step') or '-'}", "",
            f"- Run: `{report['run_id']}`",
            f"- Profile: `{report.get('profile')}`",
            f"- OK: **{report.get('ok')}**",
            f"- Created: {report.get('created_at')}", "",
            "## Selection",
        ]
        for item in report.get("selection") or []:
            lines.append(f"- `{item.get('suite')}` — {item.get('reason')}")
        lines += ["", "## Environment", "```json",
                  json.dumps(report.get("environment") or {}, ensure_ascii=False, indent=2),
                  "```", "", "## Results"]
        for result in report.get("results") or []:
            lines.append(f"### {result.get('suite')} — {result.get('status')}")
            if result.get("command"):
                lines.append(f"```\n{result['command']}\n```")
            if result.get("reason"):
                lines.append(f"- Reason: {result['reason']}")
            if result.get("log"):
                lines.append(f"- Log: `{result['log']}`")
            if result.get("screenshot"):
                lines.append(f"- Screenshot: `{result['screenshot']}`")
            if result.get("video"):
                lines.append(f"- Video: `{result['video']}`")
            if result.get("output"):
                lines += ["```text", str(result["output"])[-4000:], "```"]
        return "\n".join(lines) + "\n"
