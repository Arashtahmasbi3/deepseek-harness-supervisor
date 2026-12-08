# گزارش نهایی — اولاما، DeepSeek و داشبورد زنده

**تاریخ:** ۲۰۲۶-۱۲-۰۸، ۰۳:۰۲ (Asia/Tehran)  
**وضعیت:** ✅ همهٔ فازها و کارهای باقی‌مانده انجام شد  
**تست‌ها:** ۴۹ تست سبز + typecheck و ۲۶ تست هدفمند AI Desktop  
**soak:** ۱ ساعت، ۳۶۰۰ نمونه، ۰ خطا

---

## ۱. حکم نهایی

- Ollama سالم است: `qwen3:4b` و `qwen3:8b` نصب‌اند؛ مخزن روی مسیر واقعی C: است (junction حذف شد).
- داور دیگر بی‌صدا skip نمی‌شود: preflight اجباری + وضعیت `unreviewed`.
- پنل `/live` روی دادهٔ واقعی کار می‌کند: EEG دو کانال، ECG رویدادمحور، Task Manager، KPI، هشدار، export و SSE.
- تاریخچهٔ ۷ روزه در SQLite، هزینهٔ تخمینی DeepSeek، و proxy توکن‌شمار `11435` اضافه شده‌اند.
- کلید DeepSeek داخل AI Desktop با `safeStorage` رمزینشده و `activeProvider=deepseek` است.
- soak یک‌ساعته بدون نشتی پایدار و بدون خطای اتصال گذشت.

---

## ۲. وضعیت فعلی

| مؤلفه | وضعیت |
|---|---|
| Ollama | `127.0.0.1:11434` · ۲ مدل · `qwen3:4b` loaded · VRAM ~۲۸۳۷/۶۱۴۴ MB |
| DSH | `deepseek-flash` · usage از نشست فعال |
| پنل زنده | `http://127.0.0.1:8771/live` · SSE + fallback polling |
| API | `/api/live?seconds=60…86400` · `/api/live/stream` |
| Proxy | `http://127.0.0.1:11435` · native + OpenAI-compatible |
| تاریخچه | `logs/telemetry.sqlite` · retention ۷ روز · ۶٬۴۲۹ ردیف در لحظهٔ گزارش |
| AI Desktop | `activeProvider=deepseek` · کلید رمزینشده (cipher len 88) · بدون plaintext |

**اسکرین‌شات:** [`docs/img/live-sse.png`](img/live-sse.png)

![داشبورد زنده](img/live-sse.png)

> عدد ۶٪ خطا در این تصویر مربوط به یک درخواست ۴۰۰ عمدی از تست ناموفق اولیهٔ proxy است؛ بنر خطا خاموش است و آخرین وضعیت `last_error=''` است.

---

## ۳. فازها

| فاز | کار | نتیجه |
|---|---|---|
| ۰ | مسیر مدل | junction → پوشهٔ واقعی C:؛ ۴b/۸b برگشتند |
| ۱ | preflight / guard | skip بی‌صدا حذف؛ `unreviewed`؛ guard واقعی |
| ۲ | telemetry | token fields، server.log، DSH usage، `/api/live`، SSE |
| ۳ | UI | `/live` سه‌لایه با دادهٔ واقعی |
| ۴ | پایداری | هشدار، history ۷ روز، cost، e2e |
| ۵ | باقی‌مانده | proxy `11435`، SSE در UI، کلید DeepSeek، soak ۱h |

---

## ۴. تست‌ها

```text
Supervisor/telemetry/history/proxy/e2e: 49 tests, OK
AI Desktop: npm run typecheck OK
AI Desktop: 26 targeted tests OK
```

پوشش: preflight/guard/gate/runner، token fields، server-log parser، DSH usage، history/cost، proxy parser/log، HTTP e2e (healthy/missing/down).

---

## ۵. soak یک‌ساعته

```text
samples      = 3600
errors       = 0
RSS min/max  = 30.43 / 33.27 MB
RSS average  = 32.32 MB
CPU delta    = 50.36s → 217.92s over 3685.2s  (~4.55% یک هسته)
elapsed      = 61.4 دقیقه
```

نتیجه: رشد ~۲٫۸MB در یک ساعت (نوسان allocator) و بدون خطای اتصال؛ **نشتی پایدار مشاهده نشد**.

---

## ۶. کلید DeepSeek در AI Desktop

- از `.env` خوانده شد (بدون نمایش).
- با `window.api.settings.setApiKey('deepseek', key)` در خود اپ ذخیره شد؛ `safeStorage` رمزینش کرد.
- `setActiveProvider('deepseek')`.
- بررسی: `hasKey=true`، `apiKeyEnc` موجود، `plaintext_key_present=false`، `activeProvider=deepseek`.
- اپ با همین تنظیمات بالا آمد و پنجرهٔ `AI Desktop` ساخته شد.

**نکته:** در شل DSH، `ELECTRON_RUN_AS_NODE=1` باعث می‌شود اپ به‌جای Electron به‌صورت Node اجرا شود. برای اجرای اپ از این شل:

```powershell
Remove-Item Env:ELECTRON_RUN_AS_NODE
& "$env:LOCALAPPDATA\Programs\AI Desktop\AI Desktop.exe"
```

---

## ۷. تحویل

| مخزن | commit | push |
|---|---|---|
| `deepseek-harness-supervisor` | `7a29b2d` | ✅ `main` |
| `ai-desktop` | `589e400` | ✅ `master` |

هر دو مخزن clean هستند.

---

## ۸. موارد اختیاری باقی‌مانده

| مورد | توضیح |
|---|---|
| اتصال کلاینت‌ها به `11435` | برای پوشش توکن همهٔ کلاینت‌ها؛ Judge مستقیم روی 11434 می‌ماند |
| ۸b به‌عنوان داور | روی ۶GB سرریز می‌کند؛ ۴b توصیه می‌شود |
| خطای ۴۰۰ تست proxy | فقط در تاریخچهٔ server.log؛ خطای جاری نیست |

---

## ۹. فایل‌های مرجع

- [`docs/LIVE-DASHBOARD.md`](LIVE-DASHBOARD.md)
- [`docs/INCIDENT-2026-12-08.md`](INCIDENT-2026-12-08.md)
- [`docs/PHASE5-RESULT-2026-12-08.md`](PHASE5-RESULT-2026-12-08.md)
- [`docs/CHECKLIST-fixes-and-live-dashboard.md`](CHECKLIST-fixes-and-live-dashboard.md)
- [`docs/REPORT-ollama-live-dashboard.md`](REPORT-ollama-live-dashboard.md)
- [`docs/img/live-sse.png`](img/live-sse.png)

---

## ۱۰. حادثه و اصلاح ۰۳:۳۳ — «اولاما کار نمی‌کند / نبضی نیست»

**ریشه:** در لحظهٔ تست، سرویس `11434` هیچ Listener نداشت و لاگ سرور هیچ `/api/chat` نداشت. همزمان پنل فقط Judge/proxy را نبض می‌کرد، بنابراین ترافیک مستقیم اپ اولاما هرگز پالس نمی‌داد.

**اصلاح‌ها:**

- `guard` Watchdog اجرا شد: `--interval 60 --model qwen3:4b`.
- `server_requests` از `server.log` اضافه شد؛ ECG/BPM اکنون هر درخواست مدل (مستقیم، Judge، proxy) را نشان می‌دهد.
- provider محلی AI Desktop به `http://127.0.0.1:11435/v1` تغییر کرد تا توکن‌های اپ هم شمرده شوند.
- یادداشت UI: نبض از server.log، توکن فقط Judge/proxy.

**تأیید:** یک `POST /api/chat` مستقیم روی `11434` (eval=8) باعث `server_requests=2` و `BPM=2` و دو پالس ECG شد.

![پالس مستقیم](img/live-pulse.png)

**هشدارهای تصویر:** VRAM بالا به‌خاطر CS2/Steam بود (واقعی)؛ خطای ۳۳٪ یک ۴۰۰ قدیمی از تست proxy است، نه خطای جاری.
