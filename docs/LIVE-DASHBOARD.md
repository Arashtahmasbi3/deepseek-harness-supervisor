# داشبورد زندهٔ DeepSeek × Ollama — راهنما

**آدرس:** `http://127.0.0.1:8771/live`  
**API:** `/api/live?seconds=…` · **SSE:** `/api/live/stream`  
**منبع داده:** فقط telemetry واقعی؛ هیچ دادهٔ شبیه‌سازی‌شده‌ای در صفحه نیست.

---

## ۱. اجرا

```powershell
cd "C:\Users\Arash\Desktop\ollama otumasion"
python -m supervisor panel --port 8771
```

پیش‌نیازها:

- Python 3.10+ و `psutil` (`requirements.txt`)
- Node.js 22+ برای خواندن usage نشست DSH (`supervisor/zstd_usage.js`)
- Ollama روی `127.0.0.1:11434`

صفحه‌ها:

- `/` — جدول رویدادهای داور (نسخهٔ قدیمی)
- `/live` — داشبورد زنده
- `/api/live?seconds=60` — ۶۰ ثانیه
- `/api/live?seconds=3600` — ۱ ساعت (از تاریخچهٔ SQLite)
- `/api/live?seconds=86400` — ۲۴ ساعت

---

## ۲. سه لایه

| لایه | معنی | منبع |
|---|---|---|
| **EEG** | نرخ فعالیت شناختی | delta `ds_out`/`ollama_eval` از series |
| **ECG** | ریتم رویدادها | `events` (verdict/review/preflight/model_missing) |
| **Task Manager** | فشار منابع | `system` + `processes` (Ollama/DSH/Chrome/Python) |

KPIها: توکن DeepSeek/Ollama، رویداد/دقیقه، خطای مدل، VRAM، latency، هزینهٔ تخمینی.

---

## ۳. داده‌ها

| منبع | چه می‌دهد | نرخ |
|---|---|---|
| `/api/tags`, `/api/ps`, `/api/version` | مدل‌ها، load، نسخه | ۱s (version 30s cache) |
| `%LOCALAPPDATA%\Ollama\server.log` | همهٔ درخواست‌ها، ۴۰۴، bad manifest | tail ۱s |
| `nvidia-smi` | GPU/VRAM | ۱s |
| Win32 + psutil | CPU/RAM/پروسه‌ها | ۱s |
| `logs/ollama-activity.jsonl` | رویدادهای Judge + token | tail |
| `~/.dsh/sessions/**/session.v4.jsonl.zstd` | usage DeepSeek | worker ۵s |
| `logs/telemetry.sqlite` | تاریخچهٔ ۷ روز | ۱s |

---

## ۴. تاریخچه و retention

- دیتابیس: `logs/telemetry.sqlite` (WAL)
- یک ردیف در ثانیه؛ فقط مقادیر عددی (بدون prompt/secret)
- retention: **۷ روز** (پاک‌سازی هر ۵۰۰ رکورد)
- بازه‌های ۱/۵/۱۵ دقیقه از حافظه؛ ۱/۶/۲۴ ساعت از SQLite

---

## ۵. هشدارها

| شرط | نمایش |
|---|---|
| VRAM > ۹۰٪ | toast قرمز |
| نرخ خطای مدل > ۲۰٪ (حداقل ۳ درخواست) | toast زرد |
| latency > ۳۰s | toast زرد |
| سرویس قطع / مدل صفر / خطای مدل | بنر بالای صفحه |

خطاهای ابری (`/api/me`، recommendations) در بنر نمی‌آیند؛ فقط شمارش می‌شوند.

---

## ۶. هزینهٔ تخمینی

DeepSeek cost از توکن‌های نشست و قیمت‌های قابل تنظیم محاسبه می‌شود:

```text
DEEPSEEK_PRICE_INPUT_PER_M   (default 0.27 USD / 1M)
DEEPSEEK_PRICE_CACHE_PER_M   (default 0.07)
DEEPSEEK_PRICE_OUTPUT_PER_M  (default 1.10)
```

این عدد **تخمینی** است، نه صورتحساب. برای قیمت قرارداد خودت env را ست کن.

---

## ۷. تست

```powershell
python -m unittest discover -s tests -q
```

پوشش: preflight/guard/gate/runner، token fields، server-log parser، DSH usage، history/cost، HTTP e2e (healthy/missing/down).

---

## ۸. عیب‌یابی

| نشانه | بررسی |
|---|---|
| صفحه باز نمی‌شود | `Get-NetTCPConnection -LocalPort 8771` |
| `deepseek.available=false` | چند ثانیه صبر کن؛ worker در حال decompress است |
| نمودار خالی | sampler تازه شروع شده؛ ۶۰ ثانیه صبر کن |
| `cost=0` | نشست DSH usage ندارد یا مدل ناشناخته است |
| فونت لود نمی‌شود | `docs/fonts` باید موجود باشد |

**امنیت:** فقط `127.0.0.1`؛ هیچ کلید/توکنی در API یا UI نمایش داده نمی‌شود.
