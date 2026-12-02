"""Direct DeepSeek API client, used only for planning/revision.

Why not the coding agent for planning: a full harness turn costs minutes (agent
loop + tools + thinking). A plain chat call answers the same JSON in seconds.
The executor still runs through the harness; only the *planner* uses this.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request

from .settings import api_key

DEFAULT_BASE = "https://api.deepseek.com"
DEFAULT_MODEL = "deepseek-flash"


class LLMError(RuntimeError):
    pass


def available() -> bool:
    return bool(api_key())


def chat(
    system: str,
    user: str,
    model: str = "",
    max_tokens: int = 4000,
    temperature: float = 0.2,
    json_mode: bool = True,
    timeout: float = 180.0,
) -> tuple[str, dict]:
    """One completion. Returns (text, usage)."""
    key = api_key()
    if not key:
        raise LLMError("DEEPSEEK_API_KEY missing (environment or .env)")
    import os

    base = (os.environ.get("DEEPSEEK_BASE_URL") or DEFAULT_BASE).rstrip("/")
    payload: dict = {
        "model": model or os.environ.get("DEEPSEEK_MODEL") or DEFAULT_MODEL,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "max_tokens": max_tokens,
        "temperature": temperature,
        "stream": False,
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    request = urllib.request.Request(
        base + "/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {key}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")[:500]
        raise LLMError(f"HTTP {exc.code}: {body}") from exc
    except Exception as exc:  # noqa: BLE001
        raise LLMError(str(exc)) from exc
    choices = data.get("choices") or []
    if not choices:
        raise LLMError("no choices in response: " + json.dumps(data)[:300])
    text = (choices[0].get("message") or {}).get("content") or ""
    usage = data.get("usage") or {}
    return text, {
        "input": int(usage.get("prompt_tokens") or 0),
        "output": int(usage.get("completion_tokens") or 0),
        "total": int(usage.get("total_tokens") or 0),
        "finish": str(choices[0].get("finish_reason") or ""),
    }
