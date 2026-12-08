"""Live telemetry for the Ollama × DeepSeek activity dashboard.

One snapshot combines:
- Ollama API (`/api/tags`, `/api/ps`, `/api/version`)
- Ollama's GIN server log (all requests, 404s, bad manifests)
- GPU / CPU / RAM (nvidia-smi + Win32/psutil)
- Supervisor activity events (verdicts + token counters)
- DSH session usage (`assistant/message.usage` via the zstd Node helper)

The module is intentionally synchronous and cached: the HTTP panel calls
`TELEMETRY.snapshot()` at ~1 Hz and gets the same object for a short window.
"""

from __future__ import annotations

import json
import os
import threading
import time
import urllib.request
from collections import deque
from datetime import datetime

from . import activity, dsh_usage, metrics, proxy, serverlog
from .history import History

OLLAMA = "http://127.0.0.1:11434"

# DeepSeek list prices are configurable estimates (USD per 1M tokens).
# They are NOT a billing source; override them per account/contract.
DEEPSEEK_PRICES = {
    "input": float(os.environ.get("DEEPSEEK_PRICE_INPUT_PER_M", "0.27")),
    "cache": float(os.environ.get("DEEPSEEK_PRICE_CACHE_PER_M", "0.07")),
    "output": float(os.environ.get("DEEPSEEK_PRICE_OUTPUT_PER_M", "1.10")),
}


def estimate_cost(tokens: dict | None, prices: dict | None = None) -> float:
    tokens = tokens or {}
    rates = prices or DEEPSEEK_PRICES
    cost = (
        (int(tokens.get("input") or 0) * float(rates["input"]))
        + (int(tokens.get("cache_read") or 0) * float(rates["cache"]))
        + (int(tokens.get("output") or 0) * float(rates["output"]))
    ) / 1_000_000.0
    return round(cost, 4)


def _get(path: str, timeout: float = 2.5) -> dict | None:
    try:
        with urllib.request.urlopen(OLLAMA + path, timeout=timeout) as response:
            value = json.loads(response.read().decode("utf-8"))
        return value if isinstance(value, dict) else None
    except Exception:  # noqa: BLE001 - telemetry must never break the panel
        return None


class OllamaProbe:
    """Background probe for the Ollama API.

    A down Ollama on this host takes ~2 s per refused connect. Probing three
    endpoints inside a panel request made `/api/live` take 6–18 s. The probe
    runs on its own daemon thread and the snapshot only reads the last result,
    so the dashboard stays responsive even while the judge is down.
    """

    def __init__(self, timeout: float = 1.2, interval: float = 1.0):
        self.timeout = max(0.3, float(timeout))
        self.interval = max(0.5, float(interval))
        self._lock = threading.Lock()
        self._data: dict | None = None
        self._at = 0.0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._loop, name="ollama-probe", daemon=True)
        self._thread.start()

    def get(self) -> tuple[dict | None, float]:
        with self._lock:
            return self._data, self._at

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                tags = _get("/api/tags", timeout=self.timeout)
                ps = _get("/api/ps", timeout=self.timeout)
                version = _get("/api/version", timeout=self.timeout)
                data = {"tags": tags, "ps": ps, "version": version}
            except Exception:  # noqa: BLE001 - a probe must never kill its thread
                data = {"tags": None, "ps": None, "version": None}
            with self._lock:
                self._data = data
                self._at = time.time()
            self._stop.wait(self.interval)


def _event_epoch(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d %H:%M:%S").timestamp()
    except (TypeError, ValueError):
        return None


def _token(value, default=0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


class Telemetry:
    def __init__(self, log_path=None):
        self.log = serverlog.ServerLog(log_path)
        self.lock = threading.RLock()
        self.series: deque[dict] = deque(maxlen=3600)
        self.last_snapshot: dict | None = None
        self.last_at = 0.0
        self.cache_s = 0.8
        self._ds_value: dict | None = None
        self._ds_lock = threading.Lock()
        self._ds_started = False
        self._ds_stop = threading.Event()
        self._sampler_started = False
        self.probe = OllamaProbe()
        self._probe_started = False
        try:
            self.history_db: History | None = History()
        except Exception:  # noqa: BLE001 - the panel works without persistence
            self.history_db = None

    def _ensure_probe(self) -> None:
        """Start the non-blocking Ollama probe once."""
        if self._probe_started:
            return
        self._probe_started = True
        self.probe.start()

    def _ensure_ds_worker(self) -> None:
        """Decompress the DSH session off the request thread (5s cadence)."""
        if self._ds_started:
            return
        self._ds_started = True
        thread = threading.Thread(target=self._ds_loop, name="dsh-usage", daemon=True)
        thread.start()

    def start(self) -> None:
        """Pre-warm the probe and DSH worker (called by the panel at startup)."""
        self._ensure_probe()
        self._ensure_ds_worker()

    def start_sampler(self, interval: float = 1.0) -> None:
        """Continuously sample so `/live` opens with history, not an empty chart."""
        self._ensure_probe()
        self._ensure_ds_worker()
        if self._sampler_started:
            return
        self._sampler_started = True
        thread = threading.Thread(
            target=self._sampler_loop, args=(max(0.5, float(interval)),), name="telemetry-sampler", daemon=True
        )
        thread.start()

    def _sampler_loop(self, interval: float) -> None:
        while not self._ds_stop.is_set():
            try:
                self.snapshot(force=True)
            except Exception:  # noqa: BLE001 - a metrics sampler must keep running
                pass
            self._ds_stop.wait(interval)

    def _ds_loop(self) -> None:
        while not self._ds_stop.is_set():
            try:
                value = dsh_usage.read_usage(force=True)
                if value is not None:
                    with self._ds_lock:
                        self._ds_value = value
            except Exception:  # noqa: BLE001 - a metrics worker must keep running
                pass
            self._ds_stop.wait(5.0)

    # ---------- collectors ----------
    def _ollama(self, system: dict, proc: dict) -> dict:
        data, probed_at = self.probe.get()
        data = data or {}
        tags = data.get("tags")
        ps = data.get("ps")
        version = data.get("version")
        models = []
        if tags:
            for item in tags.get("models") or []:
                if not isinstance(item, dict):
                    continue
                models.append(
                    {
                        "name": item.get("name") or item.get("model") or "",
                        "size": item.get("size") or 0,
                        "modified_at": item.get("modified_at") or "",
                    }
                )
        loaded = []
        if ps:
            for item in ps.get("models") or []:
                if not isinstance(item, dict):
                    continue
                loaded.append(
                    {
                        "name": item.get("name") or item.get("model") or "",
                        "size": item.get("size") or 0,
                        "size_vram": item.get("size_vram") or 0,
                        "processor": item.get("processor") or "",
                        "context": item.get("context_length") or item.get("context") or 0,
                    }
                )
        state = self.log.snapshot()
        chat = int(state.get("chat_count", 0) or 0)
        model_errors = int(state.get("model_errors", 0) or 0)
        # An error percentage with zero chat requests is meaningless (and showed
        # a false 100% in the dashboard). Report None instead; the UI renders —.
        error_pct = (
            round(min(100.0, model_errors * 100.0 / chat), 1) if chat > 0 else None
        )
        error_label = (
            f"{model_errors} خطا از {chat} chat"
            if chat > 0
            else "هیچ درخواست chat ثبت نشده"
        )
        return {
            "up": tags is not None,
            "version": (version or {}).get("version") if version else None,
            "probe_age_s": round(time.time() - probed_at, 1) if probed_at else None,
            "models": models,
            "model_count": len(models),
            "loaded": loaded,
            "cpu_pct": proc["cpu_pct"],
            "rss_mb": proc["rss_mb"],
            "gpu_pct": system.get("gpu_pct", 0.0),
            "vram_used_mb": system.get("vram_used_mb", 0.0),
            "vram_total_mb": system.get("vram_total_mb", 0.0),
            "requests": {
                "total": state.get("total", 0),
                "chat": chat,
                "errors": model_errors,
                "all_errors": state.get("errors", 0),
                "cloud_errors": state.get("cloud_errors", 0),
                "bad_manifest": state.get("bad_manifest", 0),
                "corrupt": state.get("corrupt", 0),
                "by_path": state.get("requests", {}),
                "errors_by_path": state.get("errors_by_path", {}),
                "error_pct": error_pct,
                "error_label": error_label,
            },
            "chat_latencies": state.get("chat_latencies", []),
            "recent_requests": state.get("recent_requests", []),
            "last_error": state.get("last_model_error") or "",
            "last_cloud_error": state.get("last_error") or "",
            "last_request_ts": state.get("last_ts") or "",
        }

    def _deepseek(self, proc: dict) -> dict:
        with self._ds_lock:
            usage = self._ds_value
        tokens = (usage or {}).get("tokens") or {}
        normalized = {
            "input": _token(tokens.get("input")),
            "output": _token(tokens.get("output")),
            "cache_read": _token(tokens.get("cacheRead")),
            "cache_write": _token(tokens.get("cacheWrite")),
            "total": _token(tokens.get("total")),
        }
        return {
            "available": usage is not None,
            "session": (usage or {}).get("session") or "",
            "model": (usage or {}).get("model") or "",
            "provider": (usage or {}).get("provider") or "",
            "steps": _token((usage or {}).get("steps")),
            "tool_calls": _token((usage or {}).get("toolCalls")),
            "tokens": normalized,
            "cost_usd": estimate_cost(normalized),
            "pricing": dict(DEEPSEEK_PRICES),
            "last_time": (usage or {}).get("lastTime") or 0,
            "cpu_pct": proc["cpu_pct"],
            "rss_mb": proc["rss_mb"],
        }

    @staticmethod
    def _events(raw: list[dict], limit: int = 24) -> list[dict]:
        out = []
        for event in raw[::-1][:limit]:
            out.append(
                {
                    "ts": event.get("ts"),
                    "kind": event.get("kind"),
                    "model": event.get("model"),
                    "ok": event.get("ok"),
                    "verdict": event.get("verdict"),
                    "confidence": event.get("confidence"),
                    "latency_s": event.get("latency_s"),
                    "detail": event.get("detail"),
                    "prompt_eval_count": event.get("prompt_eval_count"),
                    "eval_count": event.get("eval_count"),
                }
            )
        return out

    @staticmethod
    def _tokens(raw: list[dict]) -> dict:
        prompt = sum(_token(e.get("prompt_eval_count")) for e in raw)
        evaluation = sum(_token(e.get("eval_count")) for e in raw)
        return {"prompt": prompt, "eval": evaluation, "total": prompt + evaluation}

    @staticmethod
    def _recent_events(raw: list[dict], seconds: int = 60) -> list[dict]:
        cutoff = time.time() - seconds
        return [e for e in raw if (_event_epoch(e.get("ts")) or 0) >= cutoff]

    # ---------- public ----------
    def snapshot(self, force: bool = False) -> dict:
        with self.lock:
            now = time.time()
            if (
                not force
                and self.last_snapshot is not None
                and now - self.last_at < self.cache_s
            ):
                return self.last_snapshot

            self._ensure_probe()
            self._ensure_ds_worker()
            self.log.poll()
            system = metrics.system()
            processes = metrics.process_usage_many(
                {
                    "ollama": ["ollama.exe", "ollama app.exe"],
                    "deepseek": ["DeepSeek Harness.exe", "dsh.exe"],
                    "chrome": ["chrome.exe"],
                    "python": ["python.exe"],
                }
            )
            ollama = self._ollama(system, processes["ollama"])
            deepseek = self._deepseek(processes["deepseek"])
            raw_events = activity.recent(120)
            proxy_events = proxy.recent(120)
            combined = raw_events + proxy_events
            combined.sort(key=lambda item: str(item.get("ts") or ""))
            events = self._events(combined)
            tokens = self._tokens(combined)
            recent = self._recent_events(combined, 60)
            server_requests = ollama.get("recent_requests") or []
            heartbeat_recent = [
                r for r in server_requests
                if (_event_epoch(r.get("ts")) or 0) >= now - 60
            ]

            last_verdict = next(
                (e for e in raw_events[::-1] if e.get("kind") == "verdict"), None
            )
            latest = combined[-1] if combined else None
            # A historical 404 in server.log must not keep the red banner on
            # forever. Only the latest event can make the current state red;
            # counters still expose the historical error count.
            last_error = ""
            if latest and latest.get("ok") is False:
                last_error = (
                    f"{latest.get('ts')} {latest.get('kind')}: "
                    f"{latest.get('detail') or latest.get('verdict')}"
                )

            judge_events = [e for e in raw_events if e.get("kind") in {"verdict", "review"}]
            last_judge = last_verdict or (judge_events[-1] if judge_events else None)
            last_judge_ts = (last_judge or {}).get("ts")
            judge_age = None
            if last_judge_ts:
                judge_age = max(0.0, round(now - (_event_epoch(last_judge_ts) or now), 1))
            judge = {
                "calls": len(judge_events),
                "last_ts": last_judge_ts,
                "age_s": judge_age,
                "idle": judge_age is None or judge_age > 600,
                "idle_minutes": round((judge_age or 0) / 60.0, 1) if judge_age is not None else None,
                "model": (last_judge or {}).get("model") or "",
            }

            sample = {
                "t": now,
                "ollama_cpu": ollama.get("cpu_pct", 0.0),
                "ollama_eval": tokens["eval"],
                "ds_out": deepseek["tokens"]["output"],
                "system_cpu": system.get("cpu_pct", 0.0),
                "system_ram": system.get("ram_pct", 0.0),
                "system_gpu": system.get("gpu_pct", 0.0),
                "vram": system.get("vram_used_mb", 0.0),
            }
            previous = self.series[-1] if self.series else None
            self.series.append(sample)
            dt = max(0.001, sample["t"] - (previous or sample)["t"]) if previous else 0.0

            def rate(key: str) -> float:
                if not previous or dt <= 0:
                    return 0.0
                return round(max(0.0, (sample[key] - previous.get(key, 0)) / dt), 2)

            history = list(self.series)[-120:]
            series = self._series_payload(history)

            snapshot = {
                "ts": now,
                "ollama": {
                    **ollama,
                    "tokens": tokens,
                    "last_verdict": last_verdict,
                },
                "deepseek": deepseek,
                "system": system,
                "processes": processes,
                "events": events,
                "judge": judge,
                "server_requests": server_requests,
                "rates": {
                    "ollama_eval_per_s": rate("ollama_eval"),
                    "deepseek_output_per_s": rate("ds_out"),
                    "events_per_min": len(recent),
                    "bpm": min(180, len(heartbeat_recent)),
                },
                "last_error": last_error,
                "series": series,
            }
            self.last_snapshot = snapshot
            self.last_at = now
            if self.history_db is not None:
                try:
                    self.history_db.record(snapshot)
                except Exception:  # noqa: BLE001
                    pass
            return snapshot

    @staticmethod
    def _series_payload(history: list[dict]) -> dict:
        return {
            "t": [round(item["t"], 3) for item in history],
            "ollama_cpu": [item["ollama_cpu"] for item in history],
            "ollama_eval": [item["ollama_eval"] for item in history],
            "ds_out": [item["ds_out"] for item in history],
            "system_cpu": [item["system_cpu"] for item in history],
            "system_ram": [item["system_ram"] for item in history],
            "system_gpu": [item["system_gpu"] for item in history],
            "vram": [item["vram"] for item in history],
        }

    def history(self, seconds: int = 120) -> dict:
        """Return the series for the requested window (60..7*86400 seconds)."""
        seconds = max(60, min(7 * 86400, int(seconds)))
        with self.lock:
            cutoff = time.time() - seconds
            items = [item for item in self.series if item["t"] >= cutoff]
        # The in-memory buffer is 1 hour; for longer windows, and for a panel
        # that just restarted, fall back to the persistent scalar history.
        if self.history_db is not None and (
            seconds > 900 or len(items) < min(30, max(2, seconds // 2))
        ):
            try:
                stored = self.history_db.series(seconds)
                if stored["t"]:
                    return stored
            except Exception:  # noqa: BLE001
                pass
        return self._series_payload(items)


TELEMETRY = Telemetry()
