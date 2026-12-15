"""External, hash-guarded acceptance checks.

Acceptance files live under `projects/<name>/acceptance/`, outside the
producer's writable workspace. A changed acceptance file is a security failure:
the producer is not allowed to rewrite the proof of its own work.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from . import evidence, security


def _iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _hash(payload: dict) -> str:
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class AcceptanceStore:
    def __init__(self, project):
        self.project = project
        self.dir = Path(project.dir) / "acceptance"
        self.path = self.dir / "index.json"
        self.data = self._load()

    def _load(self) -> dict:
        try:
            value = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            value = {}
        if not isinstance(value, dict) or not isinstance(value.get("steps"), dict):
            value = {"version": 1, "steps": {}, "created_at": _iso()}
        value.setdefault("steps", {})
        return value

    def _save(self) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)

    def step_path(self, step_id: str) -> Path:
        return self.dir / f"{step_id}.json"

    def external_test_dir(self, step_id: str) -> Path:
        return self.dir / "tests" / str(step_id)

    def test_hashes(self, step) -> dict:
        directory = self.external_test_dir(step.id)
        if not directory.is_dir():
            return {}
        return {
            path.name: hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(directory.glob("test_*.py"))
        }

    def check_test_integrity(self, step) -> str:
        """Seal external test files on first use; later changes are rejected."""
        hashes = self.test_hashes(step)
        if not hashes:
            return ""
        entry = self.data["steps"].setdefault(str(step.id), {})
        stored = entry.get("test_hashes")
        if stored is None:
            entry["test_hashes"] = hashes
            self._save()
            return ""
        if stored != hashes:
            return "external acceptance tests changed since first seal"
        return ""

    def sync(self, steps: list[dict]) -> dict:
        """Write acceptance snapshots for all steps (called at plan write)."""
        self.dir.mkdir(parents=True, exist_ok=True)
        for raw in steps:
            step_id = str(raw.get("id") or "")
            if not step_id:
                continue
            payload = {
                "step_id": step_id,
                "acceptance": list(raw.get("acceptance") or []),
                "checks": list(raw.get("checks") or []),
                "command": str(raw.get("command") or ""),
                "file_scope": list(raw.get("file_scope") or []),
                "synced_at": _iso(),
            }
            payload["sha"] = _hash(payload)
            self.step_path(step_id).write_text(
                json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            self.data["steps"][step_id] = {"sha": payload["sha"],
                                           "path": str(self.step_path(step_id)),
                                           "synced_at": payload["synced_at"]}
        self.data["synced_at"] = _iso()
        self._save()
        return self.data

    def checks_for(self, step) -> tuple[list[dict], str]:
        """Return (checks, error). Legacy plans fall back to plan checks."""
        path = self.step_path(str(step.id))
        if not path.is_file():
            return list(step.checks or []), ""
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            return [], f"acceptance file unreadable: {exc}"
        provided = str(payload.get("sha") or "")
        body = {k: payload.get(k) for k in ("step_id", "acceptance", "checks",
                                            "command", "file_scope", "synced_at")}
        if not provided or _hash(body) != provided:
            return [], "acceptance file hash mismatch (tampered or incomplete)"
        indexed = (self.data.get("steps") or {}).get(str(step.id)) or {}
        if indexed.get("sha") and indexed["sha"] != provided:
            return [], "acceptance index mismatch (file replaced)"
        return list(payload.get("checks") or []), ""


def run_external_tests(project, step) -> dict | None:
    """Run sealed acceptance tests from outside the producer workspace."""
    test_dir = Path(project.dir) / "acceptance" / "tests" / str(step.id)
    tests = sorted(test_dir.glob("test_*.py")) if test_dir.is_dir() else []
    if not tests:
        return None
    store = AcceptanceStore(project)
    integrity = store.check_test_integrity(step)
    if integrity:
        return {"name": "acceptance-tests", "ok": False,
                "detail": "acceptance test integrity failed: " + integrity}
    temp = Path(tempfile.mkdtemp(prefix="acceptance-"))
    try:
        clean = temp / "workspace"
        security.isolated_copy(project, clean)
        target = clean / "__acceptance__" / "tests"
        target.mkdir(parents=True, exist_ok=True)
        (clean / "__acceptance__" / "__init__.py").write_text("", encoding="utf-8")
        (target / "__init__.py").write_text("", encoding="utf-8")
        for path in tests:
            shutil.copy2(path, target / path.name)
        env = security.scrub_env(os.environ)
        env["PYTHONPATH"] = str(clean)
        done = subprocess.run(
            [sys.executable, "-m", "unittest", "discover",
             "-s", str(target), "-t", str(clean), "-p", "test_*.py"],
            cwd=str(clean), capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=180, env=env,
        )
        output = ((done.stdout or "") + "\n" + (done.stderr or "")).strip()
        return {
            "name": "acceptance-tests",
            "ok": done.returncode == 0,
            "detail": f"external tests exit={done.returncode}; {output[-500:]}",
        }
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"name": "acceptance-tests", "ok": False,
                "detail": f"external acceptance error: {type(exc).__name__}: {exc}"}
    finally:
        shutil.rmtree(temp, ignore_errors=True)


def run_checks(project, workspace: Path, step, values: dict | None = None) -> list[dict]:
    checks, error = AcceptanceStore(project).checks_for(step)
    if error:
        return [{"name": "acceptance-integrity", "ok": False, "detail": error}]
    result = evidence.run_checks(workspace, type("StepView", (), {
        "checks": checks, "id": step.id,
    })(), values, allow_children=evidence.allow_check_children(project))
    external = run_external_tests(project, step)
    if external is not None:
        result.append(external)
    return result
