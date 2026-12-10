# داشبورد زندهٔ DeepSeek × Ollama — راهنما

**آدرس:** `http://127.0.0.1:8771/live`  
**API:** `/api/live?seconds=…` · **SSE:** `/api/live/stream`  
**Proxy توکن‌شمار:** `http://127.0.0.1:11435`  
**منبع داده:** فقط telemetry واقعی؛ هیچ دادهٔ شبیه‌سازی‌شده‌ای در صفحه نیست.

---

## ۱. اجرا

```powershell
cd "C:\Users\Arash\Desktop\ollama otumasion"
python -m supervisor panel --port 8771
python -m supervisor proxy --port 11435   # اختیاری: همهٔ کلاینت‌ها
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

**بالا نگه‌داشتن Ollama (watchdog):**

```powershell
python -m supervisor guard --interval 60 --model qwen3:4b
python -m supervisor guard --pause     # توقف موقت (اولاما دیگر خودکار بالا نمی‌آید)
python -m supervisor guard --resume
```

اگر سرویس `11434` پایین بیاید، حداکثر بعد از ۶۰ ثانیه دوباره بالا می‌آید.
`boot` این guard را خودکار بالا می‌آورد؛ برای خاموش‌کردنش `boot --no-guard`.
- `/api/live/stream` — SSE؛ صفحه به‌صورت پیش‌فرض SSE را مصرف می‌کند و در صورت خطا به polling ۱s برمی‌گردد.
- `http://127.0.0.1:11435` — proxy برای همهٔ کلاینت‌های Ollama (app/CLI/curl/Cline)؛ توکن‌ها در `logs/ollama-proxy.jsonl` ثبت می‌شوند و با activity ادغام می‌شوند.
- **ناظر خودکار:** `python -m supervisor watch --interval 15` (یا `boot` بدون `--no-watch`). فقط پروژهٔ دارای مرحلهٔ باز را پس از settle داوری می‌کند.
- **تست سلامت:** `python -m supervisor health` — کل زنجیرهٔ DSH → چک → Ollama را واقعی تست می‌کند.

> پنل «دفتر فعالیت داور» است، نه observer ترافیک DSH. اگر هیچ پروژهٔ در جریانی
> نباشد، `Ollama tok` و نمودارها صاف می‌مانند؛ این خرابی نیست. برای دیدن فعالیت،
> `watch`/`loop` را روی پروژه‌ای با مرحلهٔ باز اجرا کن.

---

## ۲. سه لایه

| لایه | معنی | منبع |
|---|---|---|
| **EEG** | نرخ فعالیت شناختی | delta `ds_out`/`ollama_eval` از series |
| **ECG** | ریتم رویدادها | `events` (verdict/review/preflight/model_missing) |
| **Task Manager** | فشار منابع | `system` + `processes` (Ollama/DSH/Chrome/Python) |

KPIها: توکن DeepSeek/Ollama، رویداد/دقیقه، خطای مدل، VRAM، latency، هزینهٔ تخمینی.

> **نبض از کجا می‌آید؟** ECG/BPM از `server_requests` (لاگ سرور) ساخته می‌شود؛ بنابراین درخواست مستقیم اپ/CLI اولاما روی `11434` هم پالس می‌دهد. **توکن DeepSeek** از Session متصل به پروژهٔ انتخاب‌شده می‌آید (`/api/projects` → `state.dsh_session` + `executor.dsh_home`)؛ بدون انتخاب پروژه هیچ Sessionی نمایش داده نمی‌شود. توکن Judge/proxy همچنان از activity/proxy خوانده می‌شود.

---

## ۳. داده‌ها

| منبع | چه می‌دهد | نرخ |
|---|---|---|
| `/api/tags`, `/api/ps`, `/api/version` | مدل‌ها، load، نسخه | ۱s (version 30s cache) |
| `%LOCALAPPDATA%\Ollama\server.log` | همهٔ درخواست‌ها، ۴۰۴، bad manifest، **نبض مستقیم** | tail ۱s |
| `nvidia-smi` | GPU/VRAM | ۱s |
| Win32 + psutil | CPU/RAM/پروسه‌ها | ۱s |
| `logs/ollama-activity.jsonl` | رویدادهای Judge + token | tail |
| `~/.dsh/sessions/**` یا `executor.dsh_home` | usage DeepSeek فقط برای Session پروژهٔ انتخاب‌شده | کش ۴s |
| `logs/telemetry.sqlite` | تاریخچهٔ ۷ روز (schema 3، `ds_out`/`project`/quality) | ۱s |
| `logs/ollama-proxy.jsonl` | توکن همهٔ کلاینت‌های proxy | هر درخواست |

---

## ۴. تاریخچه و retention

- دیتابیس: `logs/telemetry.sqlite` (WAL، schema 3)
- یک ردیف در ثانیه؛ فقط مقادیر عددی (بدون prompt/secret)
- `ds_out` می‌تواند NULL باشد (`unknown` / `legacy-unverified`)؛ صفر جعلی ندارد
- `project` و `ds_out_quality` برای اتصال/اعتماد داده
- ردیف‌های قبل از migration در `samples_legacy_*` و backup `*.bak-*` حفظ شده‌اند
- retention: **۷ روز** (پاک‌سازی هر ۵۰۰ رکورد)
- بازه‌های ۱/۵/۱۵ دقیقه از حافظه؛ ۱/۶/۲۴ ساعت از SQLite (per project وقتی `project` بدهی)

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

## ۷. proxy توکن‌شمار (همهٔ کلاینت‌ها)

```powershell
python -m supervisor proxy --port 11435
```

سپس کلاینت (Ollama app، Cline، curl، …) را به `http://127.0.0.1:11435` وصل کن. مسیرهای زیر پشتیبانی می‌شوند:

- `/api/chat` و `/api/generate` (Ollama native، stream و non-stream)
- `/v1/chat/completions` و `/v1/completions` (OpenAI-compatible)

برای هر درخواست، `prompt_eval_count`/`eval_count` در `logs/ollama-proxy.jsonl` ثبت می‌شود و telemetry آن را با activity جمع می‌زند. Judge مستقیم به `11434` می‌رود؛ بنابراین double-count نمی‌شود.

---

## ۸. SSE

صفحه به‌صورت پیش‌فرض `EventSource('/api/live/stream')` را باز می‌کند. اگر SSE قطع شود، به polling ۱s برمی‌گردد. برای بازه‌های بلند، ابتدا یک seed از `/api/live?seconds=…` گرفته می‌شود و سپس نمونه‌های SSE به آن اضافه می‌شوند.

---

## ۹. تست

```powershell
python -m unittest discover -s tests -q
```

پوشش: preflight/guard/gate/runner، token fields، server-log parser، DSH usage، history/cost، proxy parser/log، HTTP e2e (healthy/missing/down).

---

## ۱۰. عیب‌یابی

| نشانه | بررسی |
|---|---|
| صفحه باز نمی‌شود | `Get-NetTCPConnection -LocalPort 8771` |
| `deepseek.available=false` | چند ثانیه صبر کن؛ worker در حال decompress است |
| نمودار خالی | sampler تازه شروع شده؛ ۶۰ ثانیه صبر کن |
| **نبض ندارد ولی Ollama بالاست** | درخواست مستقیم `/api/chat` بزن؛ نبض از server.log می‌آید. اگر هیچ درخواستی نیست، صاف بودن طبیعی است |
| **Ollama پایین است** | `python -m supervisor guard --interval 60 --model qwen3:4b` را اجرا کن؛ یا `ollama list` |
| VRAM بالا | CS2/Chrome/بازی را ببند؛ هشدار واقعی است |
| `cost=0` | نشست DSH usage ندارد یا مدل ناشناخته است |
| فونت لود نمی‌شود | `docs/fonts` باید موجود باشد |

**امنیت:** فقط `127.0.0.1`؛ هیچ کلید/توکنی در API یا UI نمایش داده نمی‌شود.
