# نتیجهٔ اجرای گزینهٔ A — انتقال مخزن اولاما به مسیر واقعی C:

**تاریخ اجرا:** ۲۰۲۶-۱۲-۰۷، ۲۳:۱۴ تا ۲۳:۱۸ (Asia/Tehran)  
**وضعیت:** ✅ موفق  
**هدف:** حذف junction و انتقال کامل مخزن ۷٫۷۲GB به `C:\Users\Arash\.ollama\models`، بدون از دست دادن داده، سپس بازگرداندن مدل‌ها و تأیید داوری.

---

## ۱. خلاصهٔ نتیجه

| مورد | قبل | بعد |
|---|---|---|
| مسیر مؤثر مدل | `C:\Users\Arash\.ollama\models` (junction به D:) | `C:\Users\Arash\.ollama\models` (پوشهٔ واقعی) |
| `/api/tags` | `{"models":[]}` | `qwen3:4b` + `qwen3:8b` |
| `ollama list` | خالی | ۲ مدل |
| `bad manifest` | برای 4b و 8b | هیچ |
| `doctor` | `[!!] ollama judge: model 'qwen3:8b' missing` | `[ok] ollama judge: qwen3:8b ready (2 local models)` |
| داوری واقعی | ۴۰۴ | pass با اطمینان ۰٫۹۵ (۶٫۸۱s) |
| پنل ۸۷۷۱ | آخرین رویداد ۱۹:۲۷ | رویداد جدید `23:16:49` |

---

## ۲. مراحل انجام‌شده

| # | مرحله | نتیجه |
|---|---|---|
| ۱ | بررسی پیش‌نیازها | اولاما خاموش بود؛ پورت ۱۱۴۳۴ آزاد؛ C: ۲۹٫۰۵GB آزاد؛ منبع ۲۰ فایل / ۷٫۷۲GB |
| ۲ | کپی به `models.new` با robocopy | ۲۰ فایل، ۷٫۷۱۵GB، ۳۴٫۵ ثانیه، صفر خطا (`exit=1` یعنی کپی موفق) |
| ۳ | تأیید کپی | ۲۰ فایل در مبدأ و مقصد، حجم کل برابر، بدون اختلاف در مسیر/حجم |
| ۴ | حذف junction | فقط لینک حذف شد؛ D: با ۲۰ فایل دست‌نخورده ماند |
| ۵ | Swap | `models.new` → `models`؛ `LinkType` خالی؛ ۲۰ فایل / ۷٫۷۲GB |
| ۶ | راه‌اندازی اولاما | `ollama app.exe`؛ سرویس در ۲ ثانیه بالا آمد |
| ۷ | بررسی مخزن | `/api/tags` هر دو مدل را برگرداند؛ `server.log` بدون `bad manifest` |
| ۸ | تست chat 4b | پاسخ `OK`؛ ۳٫۸s؛ ۱۰۰٪ GPU؛ ۲٫۹GB |
| ۹ | تست chat 8b | پاسخ `OK`؛ ۹٫۶s؛ ۳۰٪ CPU / ۷۰٪ GPU؛ ۶٫۰GB |
| ۱۰ | `doctor` | همهٔ موارد `[ok]` |
| ۱۱ | داوری واقعی | `pass`، confidence 0.95، ۶٫۸۱s؛ رویداد در پنل ثبت شد |
| ۱۲ | پیکربندی اپ | مدل custom provider از `qwen2.5-coder:14b` به `qwen3:4b` تغییر کرد (با backup) |

---

## ۳. شواهد دقیق

### ۳٫۱. مسیر و حجم

```text
C:\Users\Arash\.ollama\models  →  پوشهٔ واقعی (LinkType خالی)
files = 20
size  = 7.72 GB
D:\SepehrAI\ollama-models      →  دست‌نخورده (backup)
C: free after = 21.32 GB
```

### ۳٫۲. مدل‌ها

```text
NAME        ID              SIZE      MODIFIED
qwen3:4b    359d7dd4bcda    2.5 GB    19 hours ago
qwen3:8b    500a1f067a9f    5.2 GB    19 hours ago
```

### ۳٫۳. تست chat

| مدل | پاسخ | eval_count | prompt_eval | load | wall | پردازنده | VRAM |
|---|---|---|---|---|---|---|---|
| qwen3:4b | OK | ۸ | ۱۵ | ۳٫۵۹s | ۳٫۸s | ۱۰۰٪ GPU | ۲٫۹GB |
| qwen3:8b | OK | ۲ | ۲۱ | ۸٫۹۵s | ۹٫۶s | ۳۰٪ CPU / ۷۰٪ GPU | ۴٫۱GB از ۶GB |

**تحلیل:** ۴b کاملاً روی GPU است و برای داور روزمره انتخاب درست است. ۸b با ۶GB VRAM به CPU سرریز می‌کند؛ برای کارهای سنگین‌تر قابل استفاده است، ولی latency بالاتری دارد.

### ۳٫۴. لاگ سرور

```text
OLLAMA_MODELS:C:\Users\Arash\.ollama\models
total blobs: 10
total unused blobs removed: 0
Listening on 127.0.0.1:11434 (version 0.40.19)
POST "/api/chat" 200 3.79s
POST "/api/chat" 200 9.59s
POST "/api/chat" 200 6.79s
```

هیچ `bad manifest` یا `corrupt manifests` در اجرای جدید نیست.

### ۳٫۵. داوری و پنل

```json
{"verdict":"pass","confidence":0.95,"reason":"تایید شده که مسیر اجرای جود یک پوشه واقعی در C: است ...","gaps":[]}
```

پنل ۸۷۷۱:

```text
آماده — آخرین فعالیت 23:16:49 2026-12-07
کل: ۹ | قبول: ۸ | رد: ۰ | خطا: ۱
23:16:49  qwen3:4b  verdict  pass  0.95  6.81s
```

اسکرین‌شات: [`docs/img/panel-after-fix.png`](img/panel-after-fix.png)

---

## ۴. تغییر پیکربندی اپ

`%APPDATA%\AI Desktop\custom-providers.json`:

```json
{
  "id": "ollama-local",
  "label": "Ollama (local)",
  "baseUrl": "http://127.0.0.1:11434/v1",
  "model": "qwen3:4b"
}
```

- نسخهٔ قبلی: `qwen2.5-coder:14b` (نصب‌نشده و نامناسب برای ۶GB).
- backup: `docs/backup/custom-providers.20261207-231738.json.bak`.
- `settings.json` عمداً دست‌نخورده ماند؛ انتخاب provider سفارشی در اپ با `customProviderId` انجام می‌شود، نه `activeProvider`. کلید DeepSeek هم باید از UI اپ وارد شود (فاز بعد).

---

## ۵. ریسک‌ها و کارهای باقی‌مانده

| مورد | وضعیت | اقدام |
|---|---|---|
| ۸b روی ۶GB | سرریز ۳۰٪ به CPU | داور روزمره = `qwen3:4b`؛ ۸b فقط در حالت آزاد |
| `guard` چک سطحی | هنوز اصلاح نشده | فاز ۱: چک `/api/tags` + مدل + backoff |
| preflight | هنوز اضافه نشده | فاز ۱: جلوگیری از skip بی‌صدا |
| token fields در activity | هنوز اضافه نشده | فاز ۲: `prompt_eval_count`/`eval_count` |
| پنل فقط Judge | هنوز | فاز ۲: telemetry + server.log + proxy |
| `settings.json` / کلید DeepSeek | باقی‌مانده | از UI اپ یا schema امن |
| D: به‌عنوان backup | ۷٫۷۲GB اشغال | بعد از ۱–۲ هفتهٔ پایدار، آزاد کن |

---

## ۶. Rollback (در صورت نیاز)

دادهٔ D: دست‌نخورده است. برای بازگشت:

1. اولاما را ببند.
2. پوشهٔ واقعی C: را به `models.real.bak` تغییر نام بده (پاک نکن).
3. junction بساز:
   ```cmd
   mklink /J "C:\Users\Arash\.ollama\models" "D:\SepehrAI\ollama-models"
   ```
4. اولاما را باز کن.

اما با توجه به موفقیت تست‌ها، rollback لازم نیست.

---

## ۷. گام بعدی

1. **فاز ۱:** preflight اجباری + اصلاح `guard.is_up` + وضعیت `unreviewed`.
2. **فاز ۲:** telemetry core، افزودن token fields، `/api/live`.
3. **فاز ۳:** UI `/live` با EEG/ECG/Task Manager.
4. **فاز ۴:** تاریخچه/هشدار/export و پیکربندی DeepSeek در اپ.

مرجع کامل: [`docs/REPORT-ollama-live-dashboard.md`](REPORT-ollama-live-dashboard.md) و [`docs/CHECKLIST-fixes-and-live-dashboard.md`](CHECKLIST-fixes-and-live-dashboard.md).
