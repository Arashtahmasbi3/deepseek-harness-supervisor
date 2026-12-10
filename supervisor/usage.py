"""Usage aggregation contract for DSH v4 sessions and headless NDJSON.

DSH v4 reports per-step usage: `inputTokens`, `outputTokens`,
`cacheReadTokens`, `cacheWriteTokens`, and `totalTokens` describe that step,
not the whole session. A session total is therefore the sum over unique steps.

The same module also supports an explicit cumulative mode for older/other
emitters: if an event declares `usageMode: "cumulative"` (or the caller passes
`mode="cumulative"`), only the latest event is used instead of summing.

Deduplication key: `(turn, step)` when present, otherwise the event `seq`,
otherwise a stable hash of the usage values + timestamp. Duplicate keys keep the
last record, so a replayed log line cannot double-count.
"""

from __future__ import annotations

import hashlib
import json
import os
from typing import Iterable


def _int(value) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def normalise(usage: dict | None) -> dict:
    usage = usage or {}
    input_tokens = _int(usage.get("inputTokens", usage.get("input_tokens", usage.get("input"))))
    output_tokens = _int(usage.get("outputTokens", usage.get("output_tokens", usage.get("output"))))
    cache_read = _int(usage.get("cacheReadTokens", usage.get("cache_read_tokens", usage.get("cache_read"))))
    cache_write = _int(usage.get("cacheWriteTokens", usage.get("cache_write_tokens", usage.get("cache_write"))))
    total = _int(usage.get("totalTokens", usage.get("total_tokens", usage.get("total"))))
    if not total:
        total = input_tokens + output_tokens + cache_read + cache_write
    return {
        "input": input_tokens,
        "output": output_tokens,
        "cache_read": cache_read,
        "cache_write": cache_write,
        "total": total,
    }


def event_key(event: dict, index: int = 0, usage: dict | None = None) -> str:
    data = event.get("data") or {}
    if data.get("turn") is not None and data.get("step") is not None:
        return f"t{data.get('turn')}:s{data.get('step')}"
    if event.get("seq") is not None:
        return f"seq:{event.get('seq')}"
    for key in ("id", "eventId", "event_id"):
        if event.get(key):
            return f"id:{event.get(key)}"
    ts = data.get("time") or event.get("time")
    if ts is not None and usage is not None:
        fingerprint = json.dumps(usage, sort_keys=True, ensure_ascii=False)
        return f"ts:{ts}:{hashlib.sha256(fingerprint.encode('utf-8')).hexdigest()[:12]}"
    return f"idx:{index}"


def declared_mode(event: dict) -> str:
    usage = (event.get("data") or {}).get("usage") or {}
    for source in (usage, event.get("data") or {}, event):
        value = source.get("usageMode") or source.get("usage_mode")
        if value in {"cumulative", "incremental"}:
            return value
    return ""


def aggregate_events(events: Iterable[dict], mode: str = "auto") -> dict:
    """Aggregate usage events.

    `events` items are `{key, usage, mode?}`; `usage` may be camelCase or
    normalized keys. Returns `{tokens, method, events, unique, uncertain}`.
    """
    records: dict[str, dict] = {}
    order_by_key: dict[str, int] = {}
    order = 0
    declared: dict[str, str] = {}
    for index, item in enumerate(events):
        usage = normalise(item.get("usage"))
        key = str(item.get("key") or f"idx:{index}")
        records[key] = usage
        order_by_key[key] = index
        declared[key] = str(item.get("mode") or "")
        order += 1

    chosen = mode or os.environ.get("DSH_USAGE_MODE") or "auto"
    if chosen == "auto":
        modes = {value for value in declared.values() if value}
        chosen = "cumulative" if "cumulative" in modes else "incremental"
    if chosen not in {"cumulative", "incremental"}:
        chosen = "incremental"

    if not records:
        return {
            "tokens": {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0, "total": 0},
            "method": chosen,
            "events": 0,
            "unique": 0,
            "uncertain": True,
        }

    if chosen == "cumulative":
        # Cumulative sessions report the running total; only the last record is
        # the session total. Do not sum it again.
        last_key = max(records, key=lambda key: order_by_key.get(key, 0))
        tokens = dict(records[last_key])
        uncertain = False
    else:
        tokens = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0, "total": 0}
        for usage in records.values():
            for key in tokens:
                tokens[key] += int(usage.get(key) or 0)
        uncertain = False
    return {
        "tokens": tokens,
        "method": chosen,
        "events": order,
        "unique": len(records),
        "uncertain": uncertain,
    }


def events_from_status_lines(lines: Iterable[str]) -> list[dict]:
    """Extract per-step usage from `dsh --json` status events."""
    out: list[dict] = []
    for index, line in enumerate(lines):
        line = (line or "").strip()
        if not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get("type") != "status" or event.get("phase") != "step_end":
            continue
        usage = event.get("usage")
        if not isinstance(usage, dict):
            continue
        out.append(
            {
                "key": event_key(event, index, usage),
                "usage": usage,
                "mode": declared_mode(event),
            }
        )
    return out
