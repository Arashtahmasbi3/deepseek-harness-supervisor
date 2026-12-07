# نتیجهٔ فاز ۳ — صفحهٔ زندهٔ `/live` روی دادهٔ واقعی

**تاریخ:** ۲۰۲۶-۱۲-۰۸، حدود ۰۰:۳۴ تا ۰۰:۵۰ (Asia/Tehran)  
**وضعیت:** ✅ انجام شد  
**آدرس:** `http://127.0.0.1:8771/live`  
**اسکرین‌شات:** [`docs/img/live-real.png`](img/live-real.png)

---

## ۱. چه ساخته شد

| بخش | توضیح |
|---|---|
| `/live` | صفحهٔ کامل RTL با چیدمان سه‌لایه: EEG، ECG، Task Manager |
| منبع داده | فقط `/api/live?seconds=…`؛ هیچ دادهٔ شبیه‌سازی‌شده‌ای ندارد |
| EEG | دو کانال DeepSeek/Ollama از delta توکن‌های واقعی + CPU/GPU |
| ECG | هر رویداد Judge/preflight یک QRS؛ رنگ pass/error؛ BPM از رویدادهای ۶۰ ثانیه |
| Task Manager | CPU/RAM/GPU/VRAM از series + مصرف پروسه‌های Ollama/DSH/Chrome/Python |
| KPI | توکن DeepSeek/Ollama، رویداد/دقیقه، خطای مدل، VRAM، latency |
| وضعیت‌ها | سالم، مدل گم‌شده، سرویس قطع، VRAM بالا، idle |
| کنترل‌ها | Pause/Resume، بازهٔ ۱m/5m/15m، export JSON/CSV |
| فونت | Vazirmatn از `/fonts/...` (بدون CDN) |
| polling | هر ۱ ثانیه؛ SSE هم روی `/api/live/stream` موجود است |

---

## ۲. اتصال به API

```text
GET /api/live?seconds=60     → سری ۶۰ ثانیه‌ای
GET /api/live?seconds=300    → سری ۵ دقیقه‌ای
GET /api/live?seconds=900    → سری ۱۵ دقیقه‌ای
GET /api/live/stream         → SSE (برای کلاینت‌های آینده)
```

`Telemetry.history(seconds)` از بافر ۳۶۰۰ نمونه‌ای، بازهٔ درخواستی را برمی‌گرداند. سری‌ها شامل:

```text
t, ollama_cpu, ollama_eval, ds_out, system_cpu, system_ram, system_gpu, vram
```

---

## ۳. رفتار صادقانه (بدون دادهٔ فیک)

- اگر مدل نباشد: بنر قرمز «هیچ مدلی در مخزن نیست» و وضعیت `۰ مدل`.
- اگر سرویس قطع باشد: بنر قرمز «سرویس اولاما پاسخ نمی‌دهد» و خط صاف.
- اگر VRAM > ۹۰٪: بنر هشدار اشباع.
- اگر رویدادی در بازه نباشد: ECG خط صاف و «در انتظار رویداد…».
- اگر DeepSeek در حال تولید نباشد: موج DeepSeek صاف می‌ماند (همان واقعیت).
- خطاهای ابری (`/api/me` و …) در بنر نمی‌آیند؛ فقط در «خطای ابری» شمارش می‌شوند.

---

## ۴. اسکرین‌شات واقعی

![پنل زندهٔ واقعی](img/live-real.png)

در این لحظه:

- Ollama: ۲ مدل، `qwen3:4b` loaded، ۲٫۰K توکن، ۰ خطای مدل، ۱۱ خطای ابری
- DeepSeek: `deepseek-flash`، ~۸۹M توکن کل
- VRAM: ۲۸۳۹ / ۶۱۴۴ MB (۴۶٪)
- ECG: یک ضربان pass در بازه (BPM ۱)؛ رویداد error قدیمی‌تر در فید دیده می‌شود ولی خارج از پنجرهٔ ۶۰ ثانیه است.
- Task Manager: جهش CPU/GPU هنگام load و داوری
- KPI: latency ۱٫۹۲s، رویداد/دقیقه ۱، DeepSeek ~۱٬۳۱۳ tok/min، Ollama ~۸۵ tok/min

---

## ۵. تست و بازبینی

- بک‌اند: ۳۵ تست سبز (فاز ۱+۲).
- صفحه: با Chrome headless در ۱۶۰۰×۱۰۰۰ رندر و بررسی شد؛ بدون خطای JS/شبکه.
- `/live` و فونت‌ها: `200`.
- `panel-8771.err` پس از رفع `ConnectionResetError` خالی است.

---

## ۶. محدودیت‌ها

1. UI فعلاً **polling ۱ ثانیه** است؛ SSE پیاده شده ولی کلاینت از آن استفاده نمی‌کند. برای فاز ۴ می‌توان SSE را جای polling گذاشت.
2. بازهٔ ۵/۱۵ دقیقه فقط از زمان اجرای پنل به بعد پر می‌شود؛ بافر ۳۶۰۰ نمونه‌ای از همان لحظه شروع می‌شود.
3. DeepSeek از **آخرین نشست DSH** می‌خواند (نه همهٔ نشست‌ها)؛ اگر نشست دیگری فعال باشد، همان را نشان می‌دهد.
4. موج DeepSeek وقتی DSH در حال تولید نیست صاف است؛ این عمدی و صادقانه است.
5. proxy `11435` برای توکن همهٔ کلاینت‌ها هنوز اختیاری و باقی است.

---

## ۷. کارهای باقی‌مانده (فاز ۴)

- هشدارهای پایدار (VRAM/error/latency) + تاریخچه در SQLite/JSONL
- export پیشرفته و retention
- جایگزینی polling با SSE + reconnect
- کلید DeepSeek در AI Desktop (۰٫۱۱)
- commit/push تغییرات

مرجع: [`CHECKLIST-fixes-and-live-dashboard.md`](CHECKLIST-fixes-and-live-dashboard.md) و [`REPORT-ollama-live-dashboard.md`](REPORT-ollama-live-dashboard.md).
