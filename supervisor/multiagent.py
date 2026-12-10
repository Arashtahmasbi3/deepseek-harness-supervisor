"""Multi-agent review, performance, budget and parallel-resource layer.

The point of this module is *more control*, not more trust: every specialized
reviewer returns evidence, the board records disagreement, and a security/test
veto cannot be overruled by a majority vote.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path


def _iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _read_json(path: Path, default: dict) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default
    return value if isinstance(value, dict) else default


def _write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


class Reviewer:
    name = "reviewer"
    domain = "general"
    weight = 1.0

    def review(self, project, step, revision, evidence: dict, issues: list[dict]) -> dict:
        raise NotImplementedError

    def verdict(self, status: str, reason: str, *, findings=None, confidence=0.8,
                severity="medium", evidence=None) -> dict:
        return {
            "reviewer": self.name, "domain": self.domain, "status": status,
            "verdict": "pass" if status == "pass" else "fail",
            "reason": reason, "findings": findings or [],
            "confidence": float(confidence), "severity": severity,
            "evidence": evidence or {}, "weight": self.weight,
        }


class SecurityReviewer(Reviewer):
    name = "security"
    domain = "security"
    weight = 2.0

    def review(self, project, step, revision, evidence, issues):
        findings = []
        files = evidence.get("files") or []
        for path in files:
            if any(name in str(path).lower() for name in
                   (".env", "secret", "credential", "id_rsa", "private", "production")):
                findings.append({"title": "sensitive file changed", "file": path,
                                 "severity": "critical"})
        diff = str(evidence.get("diff") or "")
        if re.search(r"(api[_-]?key|secret|password|token)\s*[:=]\s*['\"][^'\"]+", diff, re.I):
            findings.append({"title": "possible secret in diff", "severity": "critical"})
        for issue in issues or []:
            if issue.get("category") == "security":
                findings.append({"title": issue.get("title"), "severity": issue.get("severity"),
                                 "evidence": issue.get("detail")})
        auth_change = any(re.search(r"(auth|permission|security|login|token)", str(path), re.I)
                          for path in files)
        tests = evidence.get("tests") or {}
        results = tests.get("results") or []
        security_tested = any(r.get("suite") in {"security", "authz"} and
                              r.get("status") == "pass" for r in results)
        if auth_change and not security_tested:
            findings.append({"title": "auth change without security/authz test evidence",
                             "severity": "high"})
        if findings:
            return self.verdict("fail", "security findings require a fix", findings=findings,
                                confidence=0.95, severity="critical")
        return self.verdict("pass", "no security finding in this evidence", confidence=0.85)


class UIReviewer(Reviewer):
    name = "ui"
    domain = "ui"
    weight = 1.2

    def review(self, project, step, revision, evidence, issues):
        files = evidence.get("files") or []
        ui_change = any(re.search(r"(\.css|\.scss|\.vue|\.tsx|\.jsx|/ui/|/pages?/|/components?/)",
                                  str(path), re.I) for path in files)
        if not ui_change:
            return self.verdict("pass", "no UI surface changed", confidence=0.9)
        tests = evidence.get("tests") or {}
        results = tests.get("results") or []
        visual = [r for r in results if r.get("suite") in {"browser", "visual", "ui"}]
        failed = [r for r in visual if r.get("status") in {"fail", "error"}]
        if failed:
            return self.verdict("fail", "UI/browser evidence failed",
                                findings=[{"title": r.get("reason") or r.get("status"),
                                           "suite": r.get("suite")} for r in failed],
                                confidence=0.95, severity="high")
        if not visual:
            return self.verdict("fail", "UI changed without browser/visual evidence",
                                confidence=0.9, severity="high")
        side_effects = []
        for result in visual:
            side_effects += result.get("console_errors") or []
            side_effects += result.get("page_errors") or []
            side_effects += result.get("http_errors") or []
        if side_effects:
            return self.verdict("fail", "browser console/network errors",
                                findings=[{"title": str(item)[:300]} for item in side_effects[:10]],
                                confidence=0.95, severity="high")
        return self.verdict("pass", "UI evidence is present and passing", confidence=0.9)


class ArchitectureReviewer(Reviewer):
    name = "architecture"
    domain = "architecture"
    weight = 1.0

    def review(self, project, step, revision, evidence, issues):
        outside = evidence.get("outside_scope") or []
        if outside:
            return self.verdict("fail", "changes outside declared scope",
                                findings=[{"title": "out of scope", "file": p} for p in outside],
                                confidence=0.95, severity="high")
        files = evidence.get("files") or []
        max_changed = int((project.section("reviewers") or {}).get("max_changed_files") or 40)
        if len(files) > max_changed:
            return self.verdict("fail", f"too many files changed ({len(files)} > {max_changed})",
                                confidence=0.8, severity="medium")
        if not evidence.get("diff"):
            return self.verdict("pass", "no diff to review", confidence=0.8)
        return self.verdict("pass", "scope and change size are within policy", confidence=0.85)


class TestEngineer(Reviewer):
    name = "test-engineer"
    domain = "test"
    weight = 1.5

    def review(self, project, step, revision, evidence, issues):
        tests = evidence.get("tests")
        if tests is None:
            return self.verdict("fail", "no test orchestrator evidence", confidence=0.9,
                                severity="high")
        if not tests.get("ok"):
            failed = [(r.get("suite"), r.get("status")) for r in (tests.get("results") or [])
                      if r.get("status") in {"fail", "error", "skip"}]
            return self.verdict("fail", "test evidence is not green",
                                findings=[{"suite": s, "status": st} for s, st in failed[:10]],
                                confidence=0.95, severity="high")
        return self.verdict("pass", "selected test evidence is green", confidence=0.9)


class ReviewBoard:
    """Run specialized reviewers independently and resolve disagreement."""

    def __init__(self, reviewers: list[Reviewer] | None = None, max_workers: int = 4):
        self.reviewers = reviewers or [SecurityReviewer(), TestEngineer(),
                                       ArchitectureReviewer(), UIReviewer()]
        self.max_workers = max(1, int(max_workers))

    @classmethod
    def from_config(cls, project) -> "ReviewBoard":
        cfg = project.section("reviewers") if hasattr(project, "section") else {}
        names = cfg.get("domains") if isinstance(cfg.get("domains"), list) else None
        all_reviewers = {
            "security": SecurityReviewer, "ui": UIReviewer,
            "architecture": ArchitectureReviewer, "test": TestEngineer,
        }
        selected = [all_reviewers[name]() for name in (names or all_reviewers) if name in all_reviewers]
        return cls(selected, max_workers=int(cfg.get("max_workers") or 4))

    def review(self, project, step, revision, evidence, issues) -> dict:
        reviews = []
        with ThreadPoolExecutor(max_workers=self.max_workers) as pool:
            futures = {
                pool.submit(reviewer.review, project, step, revision, evidence, issues): reviewer
                for reviewer in self.reviewers
            }
            for future in as_completed(futures):
                reviewer = futures[future]
                try:
                    reviews.append(future.result())
                except Exception as exc:  # noqa: BLE001
                    reviews.append({"reviewer": reviewer.name, "domain": reviewer.domain,
                                    "verdict": "fail", "status": "error",
                                    "reason": f"reviewer crashed: {type(exc).__name__}: {exc}",
                                    "confidence": 1.0, "severity": "critical",
                                    "findings": [], "weight": reviewer.weight})
        reviews.sort(key=lambda item: item.get("reviewer", ""))
        return self.aggregate(reviews)

    def aggregate(self, reviews: list[dict]) -> dict:
        failed = [r for r in reviews if r.get("verdict") != "pass"]
        passed = [r for r in reviews if r.get("verdict") == "pass"]
        security_veto = any(r.get("reviewer") == "security" and r.get("verdict") != "pass"
                            for r in reviews)
        test_veto = any(r.get("reviewer") == "test-engineer" and r.get("verdict") != "pass"
                        for r in reviews)
        critical = [r for r in failed if r.get("severity") in {"high", "critical"}]
        disagreement = bool(failed and passed)
        requires_human = bool(
            security_veto or test_veto or critical or disagreement
        )
        if security_veto:
            verdict, reason = "fail", "security veto"
        elif test_veto:
            verdict, reason = "fail", "test-engineer veto"
        elif critical:
            verdict, reason = "fail", "blocking specialized finding"
        elif failed and not passed:
            verdict, reason = "fail", "all reviewers rejected"
        elif disagreement:
            verdict, reason = "fail", "reviewer disagreement requires human decision"
        else:
            verdict, reason = "pass", "all specialized reviewers passed"
        confidence = (sum(float(r.get("confidence") or 0) for r in reviews) / len(reviews)
                      if reviews else 0.0)
        return {
            "verdict": verdict, "status": "pass" if verdict == "pass" else "fail",
            "reason": reason, "confidence": round(confidence, 3),
            "reviews": reviews, "disagreement": disagreement,
            "requires_human": requires_human, "security_veto": security_veto,
            "test_veto": test_veto, "blocking": [r.get("reviewer") for r in critical],
        }


class ParallelExecutor:
    """Run independent callables with a bounded worker pool and priority order."""

    def __init__(self, max_workers: int = 4):
        self.max_workers = max(1, int(max_workers))

    def run(self, tasks: list[dict]) -> list[dict]:
        ordered = sorted(tasks, key=lambda task: (-int(task.get("priority") or 0),
                                                  task.get("name") or ""))
        results = []
        with ThreadPoolExecutor(max_workers=self.max_workers) as pool:
            futures = {pool.submit(task["fn"]): task for task in ordered}
            for future in as_completed(futures):
                task = futures[future]
                try:
                    value = future.result()
                    results.append({"name": task.get("name"), "ok": True, "result": value})
                except Exception as exc:  # noqa: BLE001
                    results.append({"name": task.get("name"), "ok": False,
                                    "error": f"{type(exc).__name__}: {exc}"})
        return results


class PerformanceStore:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else Path("logs") / "agent-performance.json"
        self.lock = threading.RLock()
        self.data = _read_json(self.path, {"version": 1, "agents": {}})
        self.data.setdefault("agents", {})

    def _save(self) -> None:
        with self.lock:
            _write_json(self.path, self.data)

    def record(self, agent: str, task_type: str, *, ok: bool, revisions: int = 0,
               tokens: int = 0, cost_usd: float = 0.0, duration_s: float = 0.0) -> dict:
        with self.lock:
            bucket = self.data["agents"].setdefault(agent, {})
            task = bucket.setdefault(task_type, {
                "runs": 0, "successes": 0, "failures": 0, "revisions": 0,
                "tokens": 0, "cost_usd": 0.0, "duration_s": 0.0, "last": "",
            })
            task["runs"] += 1
            task["successes" if ok else "failures"] += 1
            task["revisions"] += int(revisions)
            task["tokens"] += int(tokens)
            task["cost_usd"] = round(float(task["cost_usd"]) + float(cost_usd), 6)
            task["duration_s"] = round(float(task["duration_s"]) + float(duration_s), 3)
            task["last"] = _iso()
            bucket["_last"] = task["last"]
            self._save()
            return dict(task)

    def metrics(self, agent: str, task_type: str = "") -> dict:
        bucket = self.data["agents"].get(agent) or {}
        tasks = [bucket[task_type]] if task_type in bucket else [
            value for key, value in bucket.items() if key != "_last" and isinstance(value, dict)
        ]
        runs = sum(int(item.get("runs") or 0) for item in tasks)
        successes = sum(int(item.get("successes") or 0) for item in tasks)
        revisions = sum(int(item.get("revisions") or 0) for item in tasks)
        return {
            "agent": agent, "runs": runs, "successes": successes,
            "success_rate": round(successes / runs, 4) if runs else 0.0,
            "revisions": revisions,
            "revision_rate": round(revisions / runs, 4) if runs else 0.0,
            "tokens": sum(int(item.get("tokens") or 0) for item in tasks),
            "cost_usd": round(sum(float(item.get("cost_usd") or 0) for item in tasks), 6),
            "avg_duration_s": round(
                sum(float(item.get("duration_s") or 0) for item in tasks) / runs, 3
            ) if runs else 0.0,
        }

    def ranking(self, task_type: str = "") -> list[dict]:
        rows = [self.metrics(agent, task_type) for agent in self.data["agents"]]
        return sorted(rows, key=lambda row: (-row["success_rate"], row["revision_rate"],
                                             row["cost_usd"], row["agent"]))

    def report(self, days: int = 30) -> dict:
        cutoff = (datetime.now().astimezone() - timedelta(days=max(1, int(days)))).isoformat()
        agents = {}
        for agent, bucket in self.data["agents"].items():
            rows = []
            for task_type, value in bucket.items():
                if task_type == "_last" or not isinstance(value, dict):
                    continue
                if str(value.get("last") or "") >= cutoff:
                    rows.append({"task_type": task_type, **value})
            if rows:
                agents[agent] = rows
        return {"generated_at": _iso(), "days": int(days), "agents": agents,
                "ranking": self.ranking()}


class BudgetManager:
    def __init__(self, project):
        self.project = project
        cfg = project.section("budget") if hasattr(project, "section") else {}
        self.max_tokens = int(cfg.get("max_tokens") or 0)
        self.max_cost_usd = float(cfg.get("max_cost_usd") or 0.0)
        self.hard = bool(cfg.get("hard", True))
        self.path = Path(project.state_dir) / "budget.json"
        self.lock = threading.RLock()
        self.data = _read_json(self.path, {"used_tokens": 0, "used_cost_usd": 0.0})
        state = Path(project.state_dir) / "state.json"
        try:
            stats = (json.loads(state.read_text(encoding="utf-8")).get("stats") or {})
            self.data["used_tokens"] = max(int(self.data.get("used_tokens") or 0),
                                           int(stats.get("total_tokens") or 0))
        except (OSError, ValueError):
            pass

    def status(self) -> dict:
        remaining_tokens = max(0, self.max_tokens - int(self.data.get("used_tokens") or 0)) \
            if self.max_tokens else None
        remaining_cost = max(0.0, self.max_cost_usd - float(self.data.get("used_cost_usd") or 0)) \
            if self.max_cost_usd else None
        return {"max_tokens": self.max_tokens, "max_cost_usd": self.max_cost_usd,
                "used_tokens": int(self.data.get("used_tokens") or 0),
                "used_cost_usd": round(float(self.data.get("used_cost_usd") or 0), 6),
                "remaining_tokens": remaining_tokens, "remaining_cost_usd": remaining_cost,
                "hard": self.hard}

    def check(self, tokens: int = 0, cost_usd: float = 0.0) -> dict:
        state = self.status()
        over_tokens = bool(state["max_tokens"] and
                           state["used_tokens"] + int(tokens) > state["max_tokens"])
        over_cost = bool(state["max_cost_usd"] and
                         state["used_cost_usd"] + float(cost_usd) > state["max_cost_usd"])
        ok = not (self.hard and (over_tokens or over_cost))
        return {"ok": ok, "over_tokens": over_tokens, "over_cost": over_cost, **state}

    def consume(self, tokens: int = 0, cost_usd: float = 0.0) -> dict:
        check = self.check(tokens, cost_usd)
        if not check["ok"]:
            raise RuntimeError("budget exceeded")
        with self.lock:
            self.data["used_tokens"] = int(self.data.get("used_tokens") or 0) + int(tokens)
            self.data["used_cost_usd"] = round(float(self.data.get("used_cost_usd") or 0)
                                               + float(cost_usd), 6)
            _write_json(self.path, self.data)
        return self.status()


class AgentSelector:
    """Choose a producer by task type, capabilities and measured performance."""

    def __init__(self, registry, performance: PerformanceStore | None = None):
        self.registry = registry
        self.performance = performance or PerformanceStore()

    def select(self, task_type: str = "code", requires: list[str] | None = None,
               preferred: str = "") -> dict:
        candidates = []
        for name, adapter in self.registry.adapters.items():
            caps = adapter.capabilities()
            if any(req not in caps and caps.get(req) not in {True, "events", "process"}
                   for req in (requires or [])):
                continue
            metrics = self.performance.metrics(name, task_type)
            score = metrics["success_rate"] * 2 - metrics["revision_rate"] * 0.5
            if preferred and name == preferred:
                score += 1.0
            candidates.append({"producer": name, "score": round(score, 4),
                               "capabilities": caps, "metrics": metrics})
        candidates.sort(key=lambda item: (-item["score"], item["producer"]))
        return {"selected": candidates[0]["producer"] if candidates else "",
                "candidates": candidates,
                "reason": "performance+capability+preference"}
