# نتیجهٔ فاز ۵ — کارهای باقی‌مانده

**تاریخ:** ۲۰۲۶-۱۲-۰۸، حدود ۰۱:۲۷ تا ۰۱:۴۰ (Asia/Tehran)  
**وضعیت:** ✅ انجام شد (به‌جز دو مورد دستی/زمان‌بر)  
**تست‌ها:** ۴۹ تست، همه سبز

---

## ۱. proxy توکن‌شمار (`11435`)

فایل جدید: [`supervisor/proxy.py`](../supervisor/proxy.py)

```powershell
python -m supervisor proxy --port 11435
```

- مسیرهای پشتیبانی‌شده:
  - `/api/chat`, `/api/generate` (Ollama native، stream و non-stream)
  - `/v1/chat/completions`, `/v1/completions` (OpenAI-compatible)
- توکن‌ها در `logs/ollama-proxy.jsonl` ذخیره می‌شوند.
- telemetry رویدادهای proxy را با activity جمع می‌زند (Judge مستقیم به `11434` می‌رود؛ double-count نمی‌شود).
- `boot.py` هم proxy را روی `11435` بالا می‌آورد.

**تست واقعی:**

```text
non-stream: prompt=17 eval=16  → ثبت شد
stream:     prompt=16 eval=8   → ثبت شد (NDJSON)
```

نمونهٔ لاگ:

```json
{"ts":"2026-12-08 01:28:32","model":"qwen3:4b","kind":"proxy","path":"/api/chat","ok":true,"prompt_eval_count":17,"eval_count":16,"stream":false}
```

---

## ۲. SSE در UI

صفحهٔ `/live` اکنون:

1. با `fetch('/api/live?seconds=…')` تاریخچه را seed می‌کند.
2. `EventSource('/api/live/stream')` را باز می‌کند.
3. هر snapshot را به سری اضافه می‌کند (با trim بر اساس بازه).
4. اگر SSE قطع شود، به **polling ۱s** برمی‌گردد.

نشانگر بالای صفحه: **«زنده · SSE»** (یا «زنده · polling» در fallback).

![SSE dashboard](img/live-sse.png)

---

## ۳. اصلاح بنر خطای قدیمی

قبلاً یک ۴۰۴ قدیمی در `server.log` باعث می‌شد بنر قرمز همیشه بماند. حالا فقط **آخرین رویداد** اگر خطا باشد بنر می‌سازد؛ شمارندهٔ خطاها همچنان در KPI باقی است.

---

## ۴. تست‌ها

```text
Ran 49 tests in 4.462s
OK
```

- ۳۱ Supervisor
- ۴ telemetry
- ۵ history/cost
- ۴ HTTP e2e
- ۵ proxy parser/log

---

## ۵. soak

یک soak ۵ دقیقه‌ای (۶۰۰ نمونه، ۰٫۵s) روی حافظه/CPU پنل اجرا شد:

```text
samples      = 600
errors       = 0
RSS min/max  = 28.73 / 29.84 MB
RSS average  = 29.26 MB
CPU delta    = 2.62s → 8.67s over 339.9s  (~1.8% یک هسته)
```

نتیجه: بدون رشد پایدار حافظه و بدون خطای اتصال. فایل‌ها: `logs/soak.jsonl` و `logs/soak-summary.json` (git-ignore).

> برای soak یک‌ساعتهٔ کامل، همان اسکریپت را با ۳۶۰۰ نمونه اجرا کن؛ در این نوبت نسخهٔ کوتاه اجرا شد.

---

## ۶. کارهای باقی‌مانده

| مورد | وضعیت |
|---|---|
| کلید DeepSeek داخل AI Desktop (0.11) | دستی از UI اپ؛ کلید رمزینشده است و نباید دستی نوشته شود |
| soak یک‌ساعتهٔ کامل | کوتاه انجام شد؛ ۱h باقی است |
| تنظیم کلاینت‌ها روی `11435` | اختیاری؛ هر کلاینتی که به proxy وصل شود پوشش می‌گیرد |

---

## ۷. commit/push

پس از این فایل، تغییرات proxy/SSE/مستندات commit و push می‌شوند. (هش در پاسخ نهایی ذکر می‌شود.)
