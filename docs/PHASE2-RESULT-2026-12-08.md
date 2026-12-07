# نتیجهٔ فاز ۲ — Telemetry core و API زنده

**تاریخ:** ۲۰۲۶-۱۲-۰۸، حدود ۰۰:۰۹ تا ۰۰:۳۰ (Asia/Tehran)  
**وضعیت:** ✅ انجام شد  
**تست‌ها:** ۳۵ تست، همه سبز  
**پنل واقعی:** `http://127.0.0.1:8771` با کد جدید ری‌استارت شد.

---

## ۱. چه ساخته شد

| فایل | کار |
|---|---|
| `supervisor/activity.py` | `end(**extra)` برای token/duration؛ `note()` برای رویدادهای چرخهٔ عمر |
| `supervisor/ollama.py` | ثبت `prompt_eval_count`، `eval_count`، `eval_duration_s`، `total_duration_s`، `load_duration_s` |
| `supervisor/metrics.py` | CPU/RAM با Win32 + psutil، GPU/VRAM با nvidia-smi، مصرف پروسه‌ها |
| `supervisor/serverlog.py` | tail افزایشی `server.log`؛ تفکیک خطای مدل از خطای ابری |
| `supervisor/zstd_usage.js` | استخراج `assistant/message.usage` از نشست DSH |
| `supervisor/dsh_usage.py` | پیدا کردن آخرین نشست + کش ۴ ثانیه‌ای + فراخوانی Node |
| `supervisor/telemetry.py` | snapshot واحد از Ollama + system + DeepSeek + activity + series |
| `supervisor/ollama_panel.py` | `/api/live` و `/api/live/stream` (SSE) |
| `supervisor/loop.py` | ثبت `tick_start`، `checks_failed`، `judge_skipped` |
| `requirements.txt` | `psutil>=5.9` (Node از قبل لازم است) |

---

## ۲. API

### `GET /api/live`

```json
{
  "ts": 1796676403.5,
  "ollama": {
    "up": true,
    "version": "0.40.19",
    "models": [{"name": "qwen3:4b", "size": 2497293931}],
    "model_count": 2,
    "loaded": [{"name": "qwen3:4b", "size_vram": 2839000000, "processor": "100% GPU"}],
    "cpu_pct": 1.9,
    "rss_mb": 130.6,
    "requests": {
      "total": 64,
      "chat": 5,
      "errors": 0,
      "all_errors": 22,
      "cloud_errors": 11,
      "by_path": {"/api/chat": 5, "/api/tags": 19}
    },
    "tokens": {"prompt": 247, "eval": 47, "total": 294},
    "last_verdict": {"ts": "2026-12-08 00:14:59", "verdict": "pass", "latency_s": 6.11}
  },
  "deepseek": {
    "available": true,
    "model": "deepseek-flash",
    "provider": "deepseek-official",
    "steps": 167,
    "tool_calls": 232,
    "tokens": {"input": 208769, "output": 254332, "cache_read": 44575616, "total": 45038717}
  },
  "system": {
    "cpu_pct": 19.0, "ram_used_gb": 9.94, "ram_total_gb": 31.65,
    "ram_pct": 31.4, "gpu_pct": 0.0, "vram_used_mb": 2839.0, "vram_total_mb": 6144.0
  },
  "rates": {
    "ollama_eval_per_s": 0.0,
    "deepseek_output_per_s": 0.0,
    "events_per_min": 0,
    "bpm": 0
  },
  "last_error": "",
  "series": {
    "t": [], "ollama_cpu": [], "ollama_eval": [], "ds_out": [],
    "system_cpu": [], "system_ram": [], "system_gpu": [], "vram": []
  }
}
```

### `GET /api/live/stream`

SSE با یک snapshot در هر ثانیه:

```text
data: {"ts": ..., "ollama": {...}, "deepseek": {...}}
```

---

## ۳. اندازه‌گیری واقعی

> اعداد زیر snapshot لحظهٔ تست هستند؛ با ادامهٔ نشست، توکن‌ها و stepها زیاد می‌شوند.

| مورد | مقدار |
|---|---|
| زمان ساخت snapshot | ~۰٫۱۵ ثانیه (پس از بهینه‌سازی psutil و انتقال DSH به thread پس‌زمینه) |
| حجم `/api/live` | ~۴٬۹۳۰ بایت |
| Ollama | up، ۲ مدل، ۵ chat، ۰ خطای مدل، ۱۱ خطای ابری (`/api/me`) |
| توکن داور | ۲۴۷ prompt + ۴۷ eval (از یک داوری واقعی) |
| DeepSeek | `deepseek-flash`، ۱۶۷ step، ۲۳۲ tool call، ~۴۵M توکن کل |
| System | CPU ۱۹٪، RAM ۳۱٫۴٪، VRAM ۲۸۳۹/۶۱۴۴ MB (qwen3:4b load) |
| SSE | دو `data:` در ۲ ثانیه، بدون خطا |

---

## ۴. تفکیک مهم: خطای مدل vs خطای ابری

`server.log` هم `/api/me` و recommendations را دارد که ۴۰۳/۵۰۳ می‌دهند. این‌ها نویز ابری‌اند و نباید نرخ خطای داور را بالا ببرند.

- `ollama.requests.errors` → فقط خطاهای مسیرهای مدل (`/api/chat`, `/api/show`, `/api/tags`, …)
- `ollama.requests.all_errors` → همهٔ خطاهای HTTP
- `ollama.requests.cloud_errors` → خطاهای ابری
- `last_error` → فقط خطای مدل یا آخرین رویداد خطای activity
- `last_cloud_error` → خطای ابری جداگانه

---

## ۵. نکته‌های عملی

1. **اولین `/api/live` ممکن است `deepseek.available=false` بدهد.** decompress نشست DSH (~۱٫۵s) در یک thread پس‌زمینه انجام می‌شود و پنل با `TELEMETRY.start()` آن را prewarm می‌کند؛ اگر درخواست در کمتر از ~۱٫۵ ثانیهٔ اول برسد ممکن است false ببیند. UI باید حالت «در حال بارگذاری» داشته باشد.
2. **`deepseek_output_per_s`** از delta توکن نشست می‌آید؛ در نشست‌های طولانی می‌تواند عدد بزرگی باشد. برای نمایش، بهتر است میانگین ۵ ثانیه بگیرد.
3. **`events_per_min`** فقط رویدادهای activity را می‌شمارد؛ اگر ۶۰ ثانیه رویدادی نباشد صفر است (درست است).
4. **`series`** آخرین ۱۲۰ نمونه (~۲ دقیقه) را برمی‌گرداند؛ بافر داخلی ۳۶۰۰ نمونه است.
5. **`psutil`** نصب شد (`7.2.2`) و در `requirements.txt` ثبت شد؛ بدون آن، CPU/RSS پروسه‌ها صفر می‌شود ولی بقیهٔ پنل کار می‌کند.
6. **پنل واقعی ۸۷۷۱** با PID جدید ری‌استارت شد؛ `/api/live` روی همان پورت فعال است. صفحهٔ قدیمی `/` هم دست‌نخورده کار می‌کند.

---

## ۶. تست‌ها

```text
Ran 35 tests in 3.702s
OK
```

تست‌های جدید (`tests/test_telemetry.py`):

- ثبت token metrics در `activity.end`
- `activity.note` به‌عنوان رویداد info
- پارس `server.log`: chat/show/me + bad manifest + تفکیک model/cloud errors
- snapshot تلومتری: جمع توکن، rates، series، system

---

## ۷. کارهای باقی‌مانده

| مورد | فاز |
|---|---|
| UI `/live` با EEG/ECG/Task Manager | ۳ |
| proxy اختیاری `11435` برای token همهٔ کلاینت‌ها | ۲٫۸ (اختیاری) |
| هشدار/تاریخچه/export | ۴ |
| کلید DeepSeek در AI Desktop | ۰/۴ |

مرجع: [`CHECKLIST-fixes-and-live-dashboard.md`](CHECKLIST-fixes-and-live-dashboard.md) و [`REPORT-ollama-live-dashboard.md`](REPORT-ollama-live-dashboard.md).
