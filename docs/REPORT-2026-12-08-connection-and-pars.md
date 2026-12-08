# گزارش نهایی — اتصال DSH/Ollama و بازبینی سایت پارس توسعه طهماسب

**تاریخ:** ۲۰۲۶-۱۲-۰۸، ۰۸:۲۰ (Asia/Tehran)  
**مخزن:** `C:\Users\Arash\Desktop\ollama otumasion`  
**وضعیت اتصال داوری:** ✅ سالم و تست‌شده  
**وضعیت سایت:** ✅ ساخته‌شده؛ محتوای نمونه/دامنهٔ جای‌نگه‌دار

---

## ۱. حکم کوتاه

شبکه و آدرس‌دهی مشکل نیست:

- `127.0.0.1:11434/api/tags` → **200**
- `127.0.0.1:11434/v1/models` → **200** (`qwen3:4b`, `qwen3:8b`)
- `localhost:11434/api/tags` هم → **200** (پس فرض «localhost اشتباه است» در این ماشین صادق نیست)
- `python -m supervisor doctor` → همه سبز
- `python -m supervisor health --model qwen3:4b` → **۹/۹ بررسی OK** در ۰۸:۱۷:۲۰
- ۶۲ تست واحد → **OK**
- آخرین حکم واقعی: `qwen3:4b` → `pass` با confidence `0.99`

**اما** آن اتصالی که شما انتظار دارید — اینکه **Ollama خودِ چت/فایل‌ها را بخواند و دستور اجرا کند** — در این پروژه وجود ندارد. در معماری فعلی:

> **DeepSeek Harness کار را انجام می‌دهد؛ سوپروایزر چک می‌کند؛ Ollama فقط داور است.**

این یک مشکل شبکه نیست؛ یک **مرز معماری** است.

---

## ۲. شواهد واقعی

### ۲٫۱. پروسه‌ها

```text
python -m supervisor guard --interval 60 --model qwen3:4b
python -m supervisor sync-all --watch --interval 15
python -m supervisor watch --interval 15
python -m supervisor proxy --port 11435
python -m supervisor panel --port 8771
```

همه در حال اجرا هستند؛ پنل روی `8771`، proxy روی `11435`، Ollama روی `11434`.

### ۲٫۲. تست سرتاسری

```text
[OK] ollama_ready         guard.ensure -> ready
[OK] judge_model          qwen3:4b ready (2 local models)
[OK] preflight_gate       qwen3:4b ready
[OK] dead_judge_rejected  پورت مرده رد شد
[OK] dsh_executor         exit=0 file=True content=True
[OK] machine_checks       health.txt=PASS; CONNECTION-OK=PASS
[OK] ollama_verdict       pass (0.99)
[OK] activity_ledger      1 fresh judge event
[OK] panel_live           /api/live با ۱ رویداد تازه
نتیجه: سالم — کل زنجیره کار می‌کند.
```

آخرین رویداد تازه: `2026-12-08 08:17:20`، `kind=verdict`، `model=qwen3:4b`، `verdict=pass`.

---

## ۳. چرا راهنمای عمومی با این پروژه نمی‌خواند؟

متن راهنما برای **Custom Provider در DSH** یا اپ‌های OpenAI-compatible درست است، اما در این پروژه:

| فرض راهنما | واقعیت این پروژه |
|---|---|
| Docker/WSL و آدرس host | همه‌چیز native روی ویندوز؛ `127.0.0.1` و `localhost` هر دو جواب می‌دهند |
| Base URL باید `/v1` باشد | داور سوپروایزر از **`/api/chat` بومی Ollama** استفاده می‌کند، نه `/v1` |
| DSH به Ollama وصل است | DSH فقط با `api.deepseek.com` حرف می‌زند؛ Ollama را به‌عنوان provider نمی‌شناسد |
| API Key برای Ollama | داور اصلاً API Key نمی‌فرستد؛ کلید DeepSeek فقط برای خود DSH است |
| مدل باید در `ollama list` باشد | `qwen3:4b` و `qwen3:8b` نصب‌اند؛ مدل پیش‌فرض داور `qwen3:4b` است |
| فایروال پورت را بسته | اتصال loopback برقرار است؛ `/api/tags` و `/v1/models` هر دو 200 |

اگر **DSH را به‌عنوان کلاینت OpenAI-compatible** به Ollama وصل کنی، آن‌وقت `/v1` و مدل و کلید خالی درست است؛ ولی آن کار **داور سوپروایزر را جایگزین نمی‌کند** و یک تغییر معماری جداست.

---

## ۴. Ollama چه چیزی می‌بیند و چه چیزی نمی‌بیند؟

داور در `loop`/`runner` فقط یک **digest** می‌گیرد که در `supervisor/evidence.py` ساخته می‌شود:

- هدف پروژه (حدود ۴۰۰ کاراکتر)
- عنوان/دستور مرحله و معیارهای قبولی
- خروجی executor و فایل‌های تغییرکرده
- فهرست فایل‌های workspace
- حقایق ماشینی (`VERIFIED FACTS`)
- نتیجهٔ چک‌ها
- پیش‌نمایش حداکثر ۶ فایل، هرکدام حدود ۴۲۰ کاراکتر
- ساختار فایل‌ها و انتهای خروجی executor
- سقف کل digest: **۳۶۰۰ کاراکتر**

این را `supervisor/evidence.py:build_digest` می‌سازد و `supervisor/loop.py` / `runner.py` به `Judge.verdict` می‌دهند.

**نتیجه:**

- Ollama **کل چت DSH را نمی‌خواند**.
- Ollama **همهٔ فایل‌ها را نمی‌خواند**؛ فقط پیش‌نمایش فایل‌های تغییرکرده.
- Ollama **هیچ دستوری اجرا نمی‌کند**؛ فقط JSON حکم می‌دهد.
- خواندن چت/فایل و اجرای دستور، کار **DSH (DeepSeek)** است.

این دقیقاً همان چیزی است که در `README.md` (مرز معماری) و `docs/FIX-2026-12-08-connection.md` نوشته شده است.

---

## ۵. چرا پنل گاهی صاف است؟

`/live` «دفتر فعالیت داور» است، نه observer ترافیک DSH.

- `watch` فقط پروژه‌های دارای مرحلهٔ باز را tick می‌کند.
- اگر همهٔ پروژه‌ها `done` باشند، هیچ tick جدیدی نیست؛ نمودار صاف می‌ماند.
- `health` یک مرحلهٔ واقعی می‌سازد و در ۰۸:۱۷ یک رویداد تازه ثبت کرد.
- برای دیدن فعالیت: یک پروژه/مرحلهٔ باز بساز، یا `health`/`loop`/`run` اجرا کن.

---

## ۶. دستورات روزمره

```powershell
cd "C:\Users\Arash\Desktop\ollama otumasion"

# سلامت کامل
python -m supervisor doctor
python -m supervisor health --model qwen3:4b

# سرویس‌ها
python -m supervisor panel --port 8771
python -m supervisor proxy --port 11435
python -m supervisor guard --interval 60 --model qwen3:4b
python -m supervisor watch --interval 15

# پروژهٔ جدید
python -m supervisor init --project my-app --mode dsh
# سپس projects/my-app/goal.md را کامل کن
python -m supervisor plan --project my-app
python -m supervisor validate --project my-app
python -m supervisor run --project my-app
```

### اگر می‌خواهی DSH از Ollama به‌عنوان مدل استفاده کند

این کار جدا از داور است و باید در **Custom Provider خود DSH** انجام شود:

```text
Base URL: http://127.0.0.1:11434/v1
Model:    qwen3:4b
API Key:  خالی
```

تست:

```powershell
curl.exe http://127.0.0.1:11434/v1/models
```

در این حالت، DSH/عامل می‌تواند چت و فایل‌ها را با مدل Ollama بخواند؛ اما:
- کیفیت tool-calling مدل ۴b محدود است.
- داور سوپروایزر همچنان از `/api/chat` جداگانه استفاده می‌کند.
- برای ۶GB VRAM، ۴b انتخاب امن‌تری است.

---

## ۷. نقشهٔ تقسیم کار (برای ساخت/توسعه)

### نقش‌ها

| نقش | مسئولیت |
|---|---|
| **DSH / DeepSeek** | خواندن چت و فایل‌ها، نوشتن کد، اجرای دستورات، ساخت artifact |
| **Supervisor** | plan، چک ماشینی، git commit، هماهنگی و گزارش |
| **Ollama Judge** | فقط داوری JSON روی digest؛ نه کدنویسی، نه اجرا، نه تغییر پلن |

### فازهای پیشنهادی برای یک وب‌سایت

1. **Discovery**: مخاطب، خدمات، لوگو، دامنه، شماره، محتوای واقعی.
2. **Design system**: رنگ، فونت، تایپوگرافی، فاصله‌ها، کامپوننت‌ها.
3. **Shell**: topbar، header، nav، منوی موبایل.
4. **Hero + Focus**: پیام اصلی، CTA، سه کارت محوری.
5. **Core**: درباره، توانمندی‌ها، حوزه‌ها.
6. **Products**: محصولات، دسته‌بندی، فیلتر.
7. **Proof**: پروژه‌ها، نوار همکاری، روش کار، HSE.
8. **Conversion**: فرم تماس، فوتر، SEO/OG/sitemap.
9. **QA**: ریسپانسیو، a11y، سرعت، لینک‌ها، فرم.
10. **Deploy**: هاست/دامنه، analytics، فرم واقعی.

### نمونهٔ `plan.json`

```json
{
  "steps": [
    {
      "id": "s1",
      "title": "Design system",
      "instruction": "Create assets/css/styles.css with tokens, typography and base layout.",
      "acceptance": ["styles.css exists", "contains --ink token"],
      "checks": [
        {"type": "file_exists", "path": "assets/css/styles.css"},
        {"type": "file_contains", "path": "assets/css/styles.css", "text": "--ink"}
      ]
    },
    {
      "id": "s2",
      "title": "Hero and navigation",
      "instruction": "Build the hero, topbar and responsive navigation.",
      "acceptance": ["index.html exists", "hero heading present"],
      "checks": [
        {"type": "file_exists", "path": "index.html"},
        {"type": "file_contains", "path": "index.html", "text": "hero-title"}
      ]
    }
  ]
}
```

هر مرحله باید **حداقل یک چک ماشینی** داشته باشد؛ وگرنه `validate` رد می‌کند.

---

## ۸. بازبینی سایت پارس توسعه طهماسب

**مسیر:** `C:\Users\Arash\Desktop\pars-site`  
**اجرا:** `start.cmd` یا `python -m http.server 8765`  
**آدرس فعلی:** `http://127.0.0.1:8765/`

### چه ساخته شده

- برند **پارس توسعه طهماسب / PTT**
- هرو تیره با تصویرسازی SVG پالایشگاه
- سه کارت محوری: تأمین / ساخت سازه / مخازن
- درباره ما + Blueprint
- ۶ توانمندی
- ۶ حوزهٔ فعالیت با تب
- ۶ محصول + فیلتر «همه/تأمین/ساخت»
- ۳ پروژهٔ نمونه
- نوار حوزه‌های همکاری
- روش کار ۴ مرحله‌ای
- تعهد HSE/کیفیت/زمان‌بندی
- فرم تماس + فوتر
- منوی موبایل، شمارنده، Reveal، ریسپانسیو

### بررسی فنی

```text
index.html           64,982 bytes
focus cards          3
product cards        6
filter buttons       3
preview desktop      1600×9307
preview mobile       390×14364
overflow             0 در 1600 و 390
node --check         OK
old brand (PTTA)     ندارد
```

### ایرادها/ریسک‌ها

1. **محتوای نمونه:** آمار، گواهینامه‌ها و سه پروژه واقعی نیستند.
2. **دامنه جای‌نگه‌دار:** `parstahmasb.ir` و `info@parstahmasb.ir` فرض شده‌اند؛ دامنهٔ واقعی را بده.
3. **فرم تماس:** فقط client-side؛ برای ارسال واقعی به ایمیل/CRM وصل شود.
4. **شبکه‌های اجتماعی:** لینک‌ها `#` هستند.
5. **لوگو/عکس واقعی:** لوگو و تصویرسازی‌ها ساختگی‌اند؛ عکس کارخانه/پروژه جایگزین شود.
6. **URL لوکال:** برای انتشار باید روی هاست/دامنه قرار گیرد.

### نتیجهٔ بازبینی

از نظر ساختار، RTL، ریسپانسیو، یکپارچگی بصری و تعامل، نسخهٔ قابل ارائه است. برای نسخهٔ production فقط **محتوا/دامنه/فرم/لوگو** باقی است.

---

## ۹. جمع‌بندی

- اتصال شبکه‌ای Ollama و داور **سالم** است؛ `health` و `doctor` و ۶۲ تست این را ثابت می‌کنند.
- انتظار «Ollama چت/فایل بخواند و دستور بدهد» با معماری فعلی هم‌خوان نیست؛ DSH این کار را می‌کند و Ollama فقط داور است.
- راهنمای `/v1` برای **provider** درست است، نه برای **judge**.
- پنل صاف یعنی «داوری درخواست نشده»، نه قطع اتصال.
- سایت پارس ساخته و از نظر فنی سالم است؛ محتوای واقعی و دامنه باقی است.
