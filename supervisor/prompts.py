"""Versioned prompt registry with explicit evaluation and activation."""

from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime
from pathlib import Path


def _iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


class PromptRegistry:
    def __init__(self, project):
        self.project = project
        self.path = Path(project.state_dir) / "prompts.json"
        self.data = self._load()

    def _load(self) -> dict:
        try:
            value = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            value = {}
        if not isinstance(value, dict) or not isinstance(value.get("prompts"), dict):
            value = {"version": 1, "prompts": {}}
        value.setdefault("prompts", {})
        return value

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)

    def register(self, name: str, text: str, *, metadata: dict | None = None,
                 activate: bool = False) -> dict:
        text = str(text or "").strip()
        if not text:
            raise ValueError("prompt text is empty")
        prompt = self.data["prompts"].setdefault(name, {"active": "", "versions": {}})
        versions = prompt.setdefault("versions", {})
        version = f"v{len(versions) + 1}"
        record = {
            "version": version, "text": text,
            "sha": hashlib.sha256(text.encode("utf-8")).hexdigest()[:16],
            "created_at": _iso(), "status": "active" if activate else "proposed",
            "metadata": dict(metadata or {}), "evaluation": {},
        }
        versions[version] = record
        if activate or not prompt.get("active"):
            prompt["active"] = version
        self._save()
        return record

    def get(self, name: str) -> dict | None:
        prompt = self.data["prompts"].get(name)
        if not prompt:
            return None
        version = prompt.get("active") or ""
        return prompt.get("versions", {}).get(version)

    def versions(self, name: str) -> list[dict]:
        return list((self.data["prompts"].get(name) or {}).get("versions", {}).values())

    def evaluate(self, name: str, version: str, outcomes: list[dict]) -> dict:
        prompt = self.data["prompts"].get(name) or {}
        record = (prompt.get("versions") or {}).get(version)
        if not record:
            raise KeyError(f"unknown prompt version: {name}/{version}")
        total = len(outcomes)
        passed = sum(1 for item in outcomes if item.get("ok"))
        score = round(passed / total, 4) if total else 0.0
        record["evaluation"] = {
            "total": total, "passed": passed, "score": score,
            "evaluated_at": _iso(),
        }
        self._save()
        return record["evaluation"]

    def optimize(self, name: str, failures: list[str], *, base_version: str = "") -> dict:
        failures = [str(item).strip() for item in failures if str(item).strip()]
        prompt = self.data["prompts"].get(name) or {}
        versions = prompt.get("versions") or {}
        base = versions.get(base_version or prompt.get("active") or "") or next(
            (value for value in versions.values() if value.get("status") == "active"), None
        )
        if base is None:
            raise KeyError(f"no active prompt for {name}")
        lessons = "\n".join(f"- {item[:300]}" for item in failures[:12])
        text = base["text"] + "\n\nLESSONS FROM FAILED RUNS (fix these patterns):\n" + lessons
        return self.register(name, text, metadata={
            "optimized_from": base["version"], "failures": failures[:12],
        })

    def activate(self, name: str, version: str, *, approved: bool = False) -> dict:
        if not approved:
            raise PermissionError("prompt activation needs explicit approval")
        prompt = self.data["prompts"].get(name)
        if not prompt or version not in (prompt.get("versions") or {}):
            raise KeyError(f"unknown prompt: {name}/{version}")
        prompt["active"] = version
        prompt["versions"][version]["status"] = "active"
        prompt["versions"][version]["activated_at"] = _iso()
        self._save()
        return prompt["versions"][version]

    def report(self) -> dict:
        return {"project": self.project.name,
                "prompts": {name: {"active": value.get("active"),
                                   "versions": list((value.get("versions") or {}).keys())}
                            for name, value in self.data["prompts"].items()}}
