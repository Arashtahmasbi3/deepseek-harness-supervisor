"""Local Ollama judge: verdict only, never a plan change."""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request

from . import activity

SCHEMA = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": ["pass", "fail"]},
        "confidence": {"type": "number"},
        "reason": {"type": "string"},
        "gaps": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["verdict", "confidence", "reason", "gaps"],
}

SYSTEM = (
    "You are a strict software project auditor. You audit ONE step at a time.\n"
    "You never change the plan, never add requirements, never write code, never give new tasks.\n"
    "Rules:\n"
    "1. Verdict 'pass' ONLY when the evidence proves every acceptance criterion is satisfied.\n"
    "2. Missing, vague or promised-but-not-done work means 'fail'.\n"
    "3. Treat 'TODO', 'will do later', 'not tested' as not done.\n"
    "4. 'gaps' lists at most 3 concrete missing items, each one short sentence, in Persian.\n"
    "5. 'reason' is one short sentence in Persian.\n"
    "6. 'confidence' is 0.0-1.0; use below 0.6 when the evidence is thin.\n"
    "7. The section 'VERIFIED FACTS' is computed by code and is authoritative. "
    "Never recount or contradict it; trust its numbers.\n"
    "8. Output JSON only, no markdown, no explanation outside JSON."
)


class JudgeError(RuntimeError):
    pass


def _post(url: str, payload: dict, timeout: float) -> dict:
    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url, data=data, headers={"Content-Type": "application/json"}, method="POST"
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def _usage(reply: dict) -> dict:
    """Normalise Ollama's nanosecond counters into the event schema."""
    def seconds(key: str) -> float:
        try:
            return round(float(reply.get(key) or 0) / 1e9, 3)
        except (TypeError, ValueError):
            return 0.0

    return {
        "prompt_eval_count": int(reply.get("prompt_eval_count") or 0),
        "eval_count": int(reply.get("eval_count") or 0),
        "eval_duration_s": seconds("eval_duration"),
        "total_duration_s": seconds("total_duration"),
        "load_duration_s": seconds("load_duration"),
    }


def _extract_json(text: str) -> dict | None:
    text = (text or "").strip()
    if not text:
        return None
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.MULTILINE).strip()
    try:
        value = json.loads(text)
        return value if isinstance(value, dict) else None
    except ValueError:
        pass
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        value = json.loads(text[start : end + 1])
        return value if isinstance(value, dict) else None
    except ValueError:
        return None


class Judge:
    def __init__(self, cfg: dict):
        self.cfg = cfg or {}
        self.base_url = (self.cfg.get("base_url") or "http://127.0.0.1:11434").rstrip("/")
        self.model = self.cfg.get("model") or "qwen3:4b"
        self.timeout = float(self.cfg.get("timeout_s") or 240)

    @property
    def enabled(self) -> bool:
        return bool(self.cfg.get("enabled", True))

    def ping(self) -> tuple[bool, str]:
        try:
            with urllib.request.urlopen(self.base_url + "/api/tags", timeout=10) as response:
                data = json.loads(response.read().decode("utf-8"))
        except Exception as exc:  # noqa: BLE001 - report, never crash the loop
            return False, f"Ollama unreachable at {self.base_url}: {exc}"
        names = [m.get("name") for m in data.get("models", [])]
        if self.model not in names:
            return False, f"model {self.model!r} missing; installed: {', '.join(names) or 'none'}"
        return True, f"{self.model} ready ({len(names)} local models)"

    def ask(self, system: str, user: str, schema: dict, num_predict: int = 600) -> dict:
        """Generic structured call used for reviewing a plan, not a step."""
        activity.begin("review", self.model)
        started = time.monotonic()
        payload = {
            "model": self.model,
            "stream": False,
            "think": False,
            "keep_alive": self.cfg.get("keep_alive") or "30m",
            "format": schema,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "options": {
                "temperature": 0.05,
                "num_ctx": int(self.cfg.get("num_ctx") or 8192),
                "num_predict": num_predict,
            },
        }
        last_error = ""
        for _ in range(2):
            try:
                reply = _post(self.base_url + "/api/chat", payload, self.timeout)
            except Exception as exc:  # noqa: BLE001
                last_error = str(exc)
                continue
            content = (reply.get("message") or {}).get("content") or ""
            parsed = _extract_json(content)
            if parsed is None:
                last_error = "no parsable JSON"
                continue
            verdict = str(parsed.get("verdict") or "review").lower()
            activity.end(
                "review", self.model, True, verdict, 1.0,
                time.monotonic() - started, str(parsed.get("reason") or "")[:200],
                **_usage(reply),
            )
            return parsed
        activity.end("review", self.model, False, "error", 0.0, time.monotonic() - started, last_error or "judge unavailable")
        return {"error": last_error or "judge unavailable"}

    def verdict(self, digest: str, note: str = "") -> dict:
        activity.begin("verdict", self.model)
        started = time.monotonic()
        user = digest if not note else digest + "\n\n" + note
        payload = {
            "model": self.model,
            "stream": False,
            "think": False,
            "keep_alive": self.cfg.get("keep_alive") or "30m",
            "format": SCHEMA,
            "messages": [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": user},
            ],
            "options": {
                "temperature": float(self.cfg.get("temperature") or 0.1),
                "num_ctx": int(self.cfg.get("num_ctx") or 8192),
                "num_predict": int(self.cfg.get("num_predict") or 320),
            },
        }
        last_error = ""
        for _ in range(2):
            try:
                reply = _post(self.base_url + "/api/chat", payload, self.timeout)
            except urllib.error.HTTPError as exc:
                body = exc.read().decode("utf-8", "replace")[:300]
                last_error = f"HTTP {exc.code}: {body}"
                continue
            except Exception as exc:  # noqa: BLE001
                last_error = str(exc)
                continue
            content = (reply.get("message") or {}).get("content") or ""
            parsed = _extract_json(content)
            if not parsed:
                last_error = "judge returned no parsable JSON"
                continue
            verdict = str(parsed.get("verdict") or "").lower()
            if verdict not in {"pass", "fail"}:
                last_error = f"invalid verdict {verdict!r}"
                continue
            try:
                confidence = float(parsed.get("confidence") or 0.0)
            except (TypeError, ValueError):
                confidence = 0.0
            gaps = parsed.get("gaps") if isinstance(parsed.get("gaps"), list) else []
            result = {
                "verdict": verdict,
                "confidence": max(0.0, min(1.0, confidence)),
                "reason": str(parsed.get("reason") or "").strip(),
                "gaps": [str(g).strip() for g in gaps if str(g).strip()][:3],
                "raw": content[:500],
            }
            activity.end(
                "verdict", self.model, True, result["verdict"], result["confidence"],
                time.monotonic() - started, result["reason"], **_usage(reply),
            )
            return result
        activity.end("verdict", self.model, False, "error", 0.0, time.monotonic() - started, last_error or "judge failed")
        return {"error": last_error or "judge failed"}
