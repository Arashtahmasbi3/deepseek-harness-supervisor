# اولاما، پنل فعالیت، و داشبورد زندهٔ DeepSeek × Ollama

## گزارش تشخیص، طراحی و نقشهٔ اجرا

**زمان بررسی:** ۲۰۲۶-۱۲-۰۷، حدود ۲۱:۳۸ تا ۲۱:۵۵ (Asia/Tehran)  
**دامنهٔ بررسی:** `logs/ollama-activity.jsonl`، `logs/ollama-status.json`، `logs/guard.log`، `logs/panel.log`، لاگ سرور و اپ اولاما، مخزن مدل، `supervisor/*`، پیکربندی AI Desktop، و نشست فعلی DSH.  
**روش:** خواندن مستقیم فایل‌ها و APIهای محلی، بدون حدس؛ هر ادعا با یک شاهد مشخص شده است.

> **به‌روزرسانی اجرایی (۲۰۲۶-۱۲-۰۷، ۲۳:۱۸):** گزینهٔ A اجرا شد. مخزن ۷٫۷۲GB به `C:\Users\Arash\.ollama\models` (پوشهٔ واقعی) منتقل شد، junction حذف شد، و هر دو مدل `qwen3:4b`/`qwen3:8b` برگشتند. `doctor` کامل سبز است و یک داوری واقعی با `qwen3:4b` ثبت شد (pass، ۶٫۸۱s). جزئیات و شواهد: [`MIGRATION-RESULT-2026-12-07.md`](MIGRATION-RESULT-2026-12-07.md). بخش‌های ۱ تا ۴ این گزارش، **وضعیت قبل از اصلاح** را مستند می‌کنند و برای ریشه‌یابی معتبرند.
>
> **به‌روزرسانی فاز ۱ (۲۳:۵۵):** preflight اجباری، وضعیت `unreviewed`، اصلاح `guard.is_up` به `/api/tags` + مدل، backoff، و جلوگیری از spawn دوباره پیاده شد. ۳۱ تست سبز. جزئیات: [`PHASE1-RESULT-2026-12-07.md`](PHASE1-RESULT-2026-12-07.md).
>
> **به‌روزرسانی فاز ۲ (۰۰:۳۰):** token fields، telemetry (Ollama API + server.log + GPU/CPU/RAM + DSH usage)، `/api/live` و SSE پیاده شد. ۳۵ تست سبز. پنل ۸۷۷۱ ری‌استارت شد. جزئیات: [`PHASE2-RESULT-2026-12-08.md`](PHASE2-RESULT-2026-12-08.md).
>
> **به‌روزرسانی فاز ۳ (۰۰:۵۰):** صفحهٔ `/live` روی دادهٔ واقعی ساخته شد: EEG دو کانال، ECG رویدادمحور، Task Manager، KPI، بازهٔ ۱/۵/۱۵ دقیقه، Pause و export. اسکرین‌شات: [`docs/img/live-real.png`](img/live-real.png). جزئیات: [`PHASE3-RESULT-2026-12-08.md`](PHASE3-RESULT-2026-12-08.md).
>
> **به‌روزرسانی فاز ۴ (۰۱:۰۵):** هشدارهای VRAM/خطا/latency، تاریخچهٔ SQLite با retention ۷ روز و بازه‌های ۱/۶/۲۴ ساعت، cost تخمینی DeepSeek، تست‌های HTTP e2e و راهنمای [`LIVE-DASHBOARD.md`](LIVE-DASHBOARD.md) اضافه شدند. ۴۴ تست سبز؛ هر دو مخزن commit/push شدند. جزئیات: [`PHASE4-RESULT-2026-12-08.md`](PHASE4-RESULT-2026-12-08.md).
>
> **به‌روزرسانی فاز ۵ (باقی‌مانده):** proxy توکن‌شمار `11435` (native/OpenAI، stream/non-stream) با ادغام در telemetry، و SSE در UI با fallback به polling اضافه شد. ۴۹ تست سبز. جزئیات: [`PHASE5-RESULT-2026-12-08.md`](PHASE5-RESULT-2026-12-08.md).

---

## ۰. حکم اجرایی (خلاصهٔ یک‌صفحه‌ای)

1. **سرویس اولاما بالاست، ولی مدل قابل استفاده صفر است.** این دو با هم تناقض ندارند: `GET /api/version` جواب می‌دهد، اما `GET /api/tags` خالی است و `ollama list` هیچ مدلی ندارد.
2. **علت اصلی خرابی مدل، «خرابی فایل مدل» نیست؛ مسیر و مهاجرت manifestهاست.** ۷٫۷۲GB داده در `D:\SepehrAI\ollama-models` سالم است؛ مشکل این است که سرور مؤثر روی `C:\Users\Arash\.ollama\models` (یک junction) کار می‌کند و نسخهٔ ۰٫۴۰٫۱۹ در دنبال‌کردن junction روی ویندوز دچار رگرسیون شده است. manifestهای ۴b/۸b هم بین `manifests` و `manifests-v2` تقسیم شده‌اند.
3. **تصویر ۱۲۹۵ صفحهٔ «Apps» رابط جدید اولاما است، نه وضعیت مدل.** این صفحه کاتالوگ integrationهاست و مستقل از مخزن مدل بارگذاری می‌شود؛ بنابراین «بالا بودن سرویس» را نشان می‌دهد، نه «آماده بودن مدل» را.
4. **پنل ۸۷۷۱ یک «دفتر داوری» است، نه لاگ سرور اولاما.** فقط `Judge.ask` و `Judge.verdict` را ثبت می‌کند. بعد از ری‌استارت ۱۹:۳۳ هیچ `POST /api/chat` روی سرور ثبت نشده؛ پس هیچ رویداد جدیدی برای نمایش وجود نداشته است. پنل سالم است؛ ورودی‌اش خالی است.
5. **خطاهای متعدد اتصال، علامت‌اند نه علت.** زنجیره این است: مدل نیست → هر درخواست مدل ۴۰۴ می‌شود → کلاینت‌ها retry می‌کنند → guard با چک سطحی `/api/version` می‌گوید «برگشت» ولی مدل برنمی‌گردد → ری‌استارت‌ها اتصال و keep-alive را می‌اندازند → روی ۶GB VRAM بارگذاری مجدد کند/OOM می‌شود → کاربر «قطعی‌های متعدد» می‌بیند. پیکربندی غلط اپ (۱۴b و anthropic و بدون کلید) و خطاهای ابری ۴۰۳ هم نویز اضافه می‌کنند.

**نتیجه:** برای «کار با DeepSeek» آماده‌اید. برای «ترکیب DeepSeek + Ollama» فقط یک مانع سخت وجود دارد: بازگرداندن مدل به اولاما. اما راه‌حل درست، `ollama pull` تنها نیست؛ باید مسیر مدل/junction هم اصلاح شود. بعد از آن، داشبورد درخواستی یک لایهٔ telemetry مستقل می‌خواهد، نه یک نمودار تزئینی.

---

## ۱. شواهد کلیدی (چه چیزی را واقعاً دیدم)

| # | شاهد | مقدار / متن دقیق | معنا |
|---|---|---|---|
| ۱ | `ollama list` | خروجی خالی (فقط header) | هیچ مدلی از دید CLI وجود ندارد |
| ۲ | `GET /api/tags` | `{"models":[]}` | مخزن از دید API خالی است |
| ۳ | `GET /api/version` | `{"version":"0.40.19"}` | سرویس بالاست؛ مشکل «مدل» است نه «سرویس» |
| ۴ | `server.log` | `bad manifest ... qwen3:4b ... The system cannot find the path specified.` | manifest از مسیر مؤثر قابل خواندن نیست |
| ۵ | `server.log` | `bad manifest ... qwen3:8b ... The system cannot find the path specified.` | همین مورد برای ۸b |
| ۶ | `server.log` (server config) | `OLLAMA_MODELS:C:\Users\Arash\.ollama\models` | سرور عملاً روی مسیر junction کار می‌کند، نه `D:` |
| ۷ | junction | `C:\Users\Arash\.ollama\models` → `D:\SepehrAI\ollama-models` | ریشهٔ مشکل ۰٫۴۰: دنبال‌نکردن junction |
| ۸ | حجم مخزن | ۷٫۷۲GB؛ blob مدل ۴b = ۲٫۴۹۷GB؛ blob مدل ۸b = ۵٫۲۲۵GB | دادهٔ مدل گم نشده؛ فقط metadata/path خراب است |
| ۹ | `manifests-v2` | `ollama.com/library/qwen3/4b` و `8b` هر دو موجود (۸۵۹ بایت) | manifestهای جدید موجودند |
| ۱۰ | `manifests` (legacy) | فقط `registry.ollama.ai/library/qwen3/4b` (۱۰۲۲ بایت)؛ ۸b نیست | سرور به مسیر legacy نگاه می‌کند و ۸b را نمی‌بیند |
| ۱۱ | `logs/ollama-activity.jsonl` | ۸ رویداد؛ آخرین: `19:27:21`؛ خطای `18:54:57`: `HTTP 404: model 'qwen3:8b' not found` | آخرین داوری موفق ۱۹:۲۷ بوده؛ بعد از آن رویدادی نیست |
| ۱۲ | `server.log` بعد از ۱۹:۳۳ | هیچ `POST /api/chat` ثبت نشده؛ فقط `/api/tags`، `/api/ps`، `/api/show` ۴۰۴ | تست شما به Judge نرسیده است |
| ۱۳ | `app.log` | شروع اپ: ۱۳:۳۸، ۱۳:۵۷، ۱۴:۰۳، ۱۴:۰۸، ۱۸:۴۷، ۱۹:۳۳؛ UI روی پورت ۸۹۴۰؛ `GET /api/v1/integrations` ۲۰۰ | اپ چند بار بالا آمده؛ صفحهٔ Apps مستقل از مدل کار می‌کند |
| ۱۴ | `logs/guard.log` | ۷ بار `ollama is down — restarting`، ۶ بار `ollama is back`، ۱ بار `restart timed out` | چرخهٔ ری‌استارت واقعی بوده است |
| ۱۵ | `logs/panel.log` | چند `ConnectionAbortedError: [WinError 10053]` هنگام نوشتن پاسخ | قطع اتصال مرورگر هنگام رفرش/بستن تب؛ خطای اولاما نیست |
| ۱۶ | `settings.json` (AI Desktop) | `providers:{}`، `activeProvider:"anthropic"` | هیچ provider فعال/کلیدی در اپ نیست |
| ۱۷ | `custom-providers.json` | مدل `qwen2.5-coder:14b` روی `127.0.0.1:11434/v1` | مدل نصب‌نشده و برای ۶GB VRAM نامناسب |
| ۱۸ | نشست DSH | `assistant/message.usage` شامل `inputTokens/outputTokens/cacheReadTokens/totalTokens` | منبع واقعی مصرف توکن DeepSeek آماده است |

> نکته: `server.log` فقط از ۱۹:۳۳ به بعد را داریم؛ درخواست‌های موفق ۱۹:۲۷ در لاگ چرخیدهٔ قبلی (`server-1.log`) هستند. بنابراین «هیچ `/api/chat`» یعنی «در دورهٔ فعلی سرور»، نه «در کل تاریخ».

---

## ۲. پاسخ سؤال ۱ — اگر اولاما آماده است، چرا این تصویر را نشان می‌دهد؟

### ۲٫۱. آن تصویر چه چیزی است؟

تصویر ۱۲۹۵ صفحهٔ **Apps** در رابط جدید اولاما (نسخهٔ ۰٫۴۰) است: یک کاتالوگ integration/لانچر که کارت‌هایی مثل Claude Code، Codex CLI، OpenClaw، OpenCode، Hermes، Droid، Pi، Cline، Copilot CLI، Oh My Pi، DeepSeek Harness، Qwen Code و Terminal را نشان می‌دهد.

این صفحه از endpoint `GET /api/v1/integrations` تغذیه می‌شود (در `app.log` ساعت ۱۹:۳۳:۴۹ پاسخ ۲۰۰ ثبت شده) و **هیچ وابستگی‌ای به وجود مدل ندارد**. یعنی حتی وقتی `/api/tags` خالی است، صفحهٔ Apps کامل بارگذاری می‌شود.

### ۲٫۲. چرا «آماده» و «این تصویر» با هم سازگارند؟

«آماده» در گزارش لاگ به **سرویس** اشاره دارد:

- پروسهٔ `ollama.exe serve` روی `127.0.0.1:11434` گوش می‌دهد.
- `/api/version` پاسخ ۲۰۰ می‌دهد.
- اپ اولاما هم بالا است و UIش روی پورت ۸۹۴۰ سرو می‌شود.

اما «آماده برای ترکیب» به **مدل** نیاز دارد:

- `/api/tags` خالی است.
- `ollama list` خالی است.
- `ollama ps` هم خالی است (هیچ مدلی load نیست).

این دو سطح متفاوت‌اند: **سرویس up** ≠ **مدل ready**. صفحهٔ Apps سطح سرویس/رابط را نشان می‌دهد، نه سطح مدل را.

### ۲٫۳. چرا اپ روی همین صفحه باز شده است؟

- اپ در ۱۹:۳۳:۴۸ بالا آمده و UIاش در ۱۹:۳۳:۴۸ شروع شده است.
- در ۲۱:۳۱:۲۷ و ۲۱:۳۳:۰۹/۱۷ فقط درخواست‌های `GET /api/v1/settings` و `GET /api/v1/cloud` ثبت شده‌اند؛ یعنی پنجره/تب رابط باز یا refresh شده است.
- صفحهٔ Apps آخرین route یا route پیش‌فرض تب بوده و به احتمال زیاد از حالت/کش قبلی نمایش داده شده؛ هیچ درخواست مدل (chat/show) از این مسیر ثبت نشده است.
- چون مدلی وجود ندارد، اپ نمی‌تواند لیست مدل یا چت واقعی نشان دهد؛ بنابراین همان کاتالوگ Apps را نشان می‌دهد.

### ۲٫۴. چه چیزی را ثابت می‌کند و چه چیزی را نه؟

| ثابت می‌کند | ثابت نمی‌کند |
|---|---|
| سرویس اولاما بالا است | اینکه مدلی نصب/قابل استفاده است |
| UI و لایهٔ integrationها کار می‌کند | اینکه `qwen3:8b` آماده است |
| اپ می‌تواند کاتالوگ را بخواند | اینکه داور می‌تواند verdict بدهد |
| کاربر در تب Apps است | اینکه تست او به مدل رسیده است |

### ۲٫۵. بررسی درست در ۱۰ ثانیه

```powershell
ollama list
curl.exe -s http://127.0.0.1:11434/api/tags
ollama ps
```

اگر `list`/`tags` خالی بود، صفحهٔ Apps هرچه هم زیبا باشد، مدل آماده نیست. بعد از اصلاح مدل باید `ollama list` حداقل یک مدل نشان دهد و یک `POST /api/chat` واقعی جواب بدهد.

---

## ۳. پاسخ سؤال ۲ — چرا با اینکه تست کردم، لاگ/فعالیتی نشان نداد؟

### ۳٫۱. پنل چه چیزی را ثبت می‌کند؟

پنل ۸۷۷۱ یک **activity ledger برای داور محلی** است، نه یک log viewer برای سرور اولاما. مسیر ثبت رویداد:

```
supervisor/ollama.py  →  activity.begin(...)  →  logs/ollama-status.json
                      →  activity.end(...)    →  logs/ollama-activity.jsonl  →  panel /activity
```

فقط دو نقطه در کل کد، `activity.begin/end` را صدا می‌زنند:

- `Judge.ask(...)` برای بازبینی پلن (`kind="review"`)
- `Judge.verdict(...)` برای داوری مرحله (`kind="verdict"`)

هیچ‌کدام از این‌ها ثبت نمی‌شوند:

- `Judge.ping()` (همان چیزی که `doctor` صدا می‌زند)
- ترافیک مستقیم اپ اولاما (Chat/Apps)
- `ollama run` یا `curl` یا کلاینت‌های دیگر
- `/api/show`، `/api/ps`، `/api/tags`
- tickهایی که چک ماشینی‌شان رد شده و اصلاً به Judge نمی‌رسند
- پروژه‌ای که همهٔ مراحلش `done` است

### ۳٫۲. در این بازه دقیقاً چه اتفاقی افتاد؟

- آخرین رویداد ثبت‌شده: `2026-12-07 19:27:21` (pass، ۳٫۷۵ ثانیه).
- سرور در `19:33:49` ری‌استارت شده است.
- از آن لحظه تا الان، `server.log` هیچ `POST /api/chat` ندارد؛ فقط `/api/tags`، `/api/ps` و دو `/api/show` با ۴۰۴ در ۱۹:۳۷/۱۹:۳۸ (و بعداً ۲۱:۴۳ که مربوط به بررسی من است).
- در بازهٔ ۲۱:۳۱–۲۱:۳۳ فقط درخواست‌های UI (`settings`/`cloud`) ثبت شده‌اند.
- پس تست شما یا به صفحهٔ Apps/UI مربوط بوده، یا به `show`/`tags`، و هیچ‌کدام از این‌ها Judge نیستند. پنل درست می‌گوید «آخرین فعالیت ۱۹:۲۷:۲۱»؛ این عدد **کهنه نیست، درست است** — چون رویداد جدیدی وجود ندارد.

### ۳٫۳. چرا پنل «زنده» به نظر نمی‌رسد؟

- صفحه هر ۲ ثانیه `/status` و `/activity` را fetch می‌کند؛ کد سالم است.
- اما `/activity` فقط از `logs/ollama-activity.jsonl` می‌خواند و `recent(60)` سقف ۶۰ خط دارد. اگر فایل ۸ خط داشته باشد، همان ۸ خط را برمی‌گرداند.
- خطاهای `WinError 10053` در `panel.log` مربوط به قطع اتصال مرورگر هنگام refresh/بستن تب است؛ یعنی `self.wfile.write` با کانکشن بسته برخورد کرده. این خطا **نشانهٔ خرابی اولاما نیست** و نباید با ۴۰۴ مدل اشتباه شود.

### ۳٫۴. چرا «تست» شما رویداد نساخت؟ (چک‌لیست علت‌ها)

| اگر تست شما این بود | آیا رویداد می‌سازد؟ | چرا |
|---|---|---|
| باز کردن تب Apps / تنظیمات اپ | ❌ | هیچ Judge صدا زده نمی‌شود |
| کلیک روی کارت یک integration | ❌ | فقط UI/کامند؛ نه لزوماً chat |
| `ollama run qwen3:8b` | ❌ | مستقیم به سرور می‌رود، نه از `Judge` |
| `curl /api/chat` | ❌ | همان دلیل |
| `python -m supervisor doctor` | ❌ | `ping()` لاگ نمی‌کند |
| `loop` روی پروژهٔ `done` | ❌ | مرحله‌ای برای داوری نیست |
| `loop` با چک ماشینی رد | ❌ | `loop.py` فقط وقتی `machine_ok` است Judge را صدا می‌زند |
| `loop` با چک سبز و مدل موجود | ✅ | `verdict` ثبت می‌شود |
| `plan` با بازبینی اولاما | ✅ | `review` ثبت می‌شود |
| `verdict` با مدل غایب | ✅ (error) | `activity.end` با `verdict="error"` نوشته می‌شود |

### ۳٫۵. اصلاح ریشه‌ای برای شفافیت

پنل باید سه چیز را اضافه کند:

1. **مصرف سرور:** tail کردن `server.log` و شمارش `/api/chat`، `/api/show`، ۴۰۴ها، bad manifest، و زمان‌ها.
2. **رویدادهای چرخهٔ عمر:** `tick_start`، `checks_failed`، `judge_skipped`، `model_missing`، `preflight_failed` — حتی وقتی Judge صدا زده نمی‌شود.
3. **همهٔ کلاینت‌ها:** یک proxy محلی (مثلاً `11435`) که همهٔ ترافیک اولاما از آن عبور کند و token count را از پاسخ `/api/chat` بردارد. در نبود proxy، فقط ترافیک instrumentشده دیده می‌شود.

---

## ۴. پاسخ سؤال ۳ — مشکلات لاگ چیست و چرا این‌قدر خطای اتصال داریم؟

### ۴٫۱. ریشهٔ فنی خرابی مدل (مهم‌ترین بخش)

سرور در `server.log` صریحاً می‌گوید:

```
OLLAMA_MODELS:C:\Users\Arash\.ollama\models
corrupt manifests detected, skipping prune operation.
bad manifest ... qwen3:4b ... The system cannot find the path specified.
bad manifest ... qwen3:8b ... The system cannot find the path specified.
```

در حالی که:

- `C:\Users\Arash\.ollama\models` یک **junction** به `D:\SepehrAI\ollama-models` است.
- در `D:\...` هم `manifests-v2/ollama.com/library/qwen3/4b` و `8b` وجود دارند و هم blobهای ۲٫۵GB/۵٫۲GB.
- اما `manifests/registry.ollama.ai/library/qwen3/` فقط `4b` دارد؛ `8b` ندارد.
- ظرفیت کل مخزن ۷٫۷۲GB است؛ یعنی داده سر جای خود است.

**علت:** اولامای ۰٫۴۰ یک مهاجرت خودکار روی مخزن انجام می‌دهد و manifestهای جدید را در `manifests-v2` می‌نویسد. در ویندوز، وقتی مسیر مدل یک junction یا mount point باشد، این نسخه در دنبال‌کردن آن دچار رگرسیون می‌شود و خطای «The system cannot find the path specified» می‌دهد. این مورد در [PR #18949](https://github.com/ollama/ollama/pull/18949) به‌عنوان رگرسیون از ۰٫۴۰٫۰ گزارش شده است. صفحهٔ [The Geek Page](https://thegeekpage.com/fix-ollama-untrusted-mount-point-manifest-error-on-windows-11/) هم همین کلاس مشکل (junction/symlink/mount point در ۰٫۴۰) را توضیح می‌دهد.

**نتیجهٔ مهم:** `ollama pull qwen3:8b` به‌تنهایی ممکن است مشکل را حل نکند، چون سرور همچنان از مسیر junction می‌خواند. اول باید مسیر مؤثر مدل اصلاح شود، بعد pull/repair. اینکه `OLLAMA_MODELS` در شل روی `D:` تنظیم شده ولی سرور `C:` را گزارش می‌کند، نشان می‌دهد اپ/سرویس در این اجرا آن env را به‌کار نگرفته یا override کرده است؛ ملاک، مقدار مؤثر در `server.log` است، نه متغیر شل.

### ۴٫۲. جدول مشکلات (بر اساس لاگ + شواهد مستقیم)

| ID | مشکل | شاهد | ریشه | اثر | اولویت | اصلاح |
|---|---|---|---|---|---|---|
| P0-1 | مخزن مدل از دید سرور خالی است | `ollama list` خالی؛ `/api/tags` خالی؛ bad manifest | junction + مهاجرت ۰٫۴۰ + شکاف manifests | هر داوری ۴۰۴؛ ترکیب عملاً ممکن نیست | P0 | مسیر واقعی مدل؛ سپس pull/repair |
| P0-2 | `guard` فقط `/api/version` را چک می‌کند | `guard.py` خط ۳۶–۴۲ | health check سطحی | «برگشت» می‌گوید ولی مدل نیست؛ ری‌استارت بی‌فایده | P0 | چک `/api/tags` + وجود مدل + backoff |
| P0-3 | داور در حالت advisor بی‌صدا skip می‌شود | `gate.py` خط ۲۲–۲۸؛ `loop.py` خط ۱۱۹–۱۴۷ | تصمیم طراحی «غیرمسدودکننده» | مرحله بدون بازبینی قبول می‌شود؛ کسی خبردار نمی‌شود | P0 | preflight + وضعیت «unreviewed» + هشدار |
| P0-4 | پیکربندی AI Desktop ناقص است | `settings.json`: `providers:{}`, `activeProvider:"anthropic"` | تنظیمات ذخیره‌شده قدیمی | اپ provider/کلید ندارد؛ خطاهای auth/404 | P0 | کلید DeepSeek + provider فعال |
| P0-5 | مدل custom provider نصب‌نشده و بزرگ است | `qwen2.5-coder:14b` | انتخاب قبلی نامناسب | ۴۰۴ مدل؛ OOM/کندی | P0 | `qwen3:4b` یا `qwen3:8b` |
| P1-1 | ۸b روی ۶GB VRAM مرزی است | blob ۵٫۲۲GB؛ available ۵٫۰GiB؛ latency ۳۴s/۱۵٫۸s | VRAM کم؛ KV cache | سرریز به CPU؛ latency بالا | P1 | ۴b برای داور؛ ۸b فقط در حالت آزاد |
| P1-2 | چند مدیر هم‌زمان برای اولاما | `app.log` ۶ شروع؛ `guard.log` ۷ ری‌استارت | guard + اپ + serve | ری‌استارت/قطعی اتصال؛ از دست رفتن keep-alive | P1 | یک مدیر؛ guard بدون relaunch در صورت وجود پروسه |
| P1-3 | ollama به‌عنوان provider در DSH نیست | نشست فقط `deepseek-official` | معماری DSH | نمی‌توان Ollama را زیرعامل DSH کرد | P1 | custom provider یا داور HTTP |
| P1-4 | دو میزبان DSH روی یک home | `boot.py` میزبان‌ها را می‌کشد | جلوگیری از corrupt log | قطع/وصل میزبان؛ خطر از دست رفتن سشن | P1 | یک میزبان یا home جدا |
| P2-1 | خطاهای ابری ۴۰۳/۵۰۳ | `/api/me` ۵۰۳؛ recommendations/update ۴۰۳ | دسترسی شبکه/ابر | نویز لاگ؛ روی مدل محلی اثر ندارد | P2 | نادیده بگیر یا `OLLAMA_NO_CLOUD` |
| P2-2 | پنل فقط Judge را می‌بیند | `activity.py` فقط از `ollama.py` صدا زده می‌شود | دامنهٔ instrumentation | فعالیت واقعی دیده نمی‌شود | P1 | telemetry + server log + proxy |
| P2-3 | repo AI Desktop ۳ کامیت جلو و ۱۰ فایل dirty | گزارش لاگ | کار commitنشده | ریسک از دست رفتن تغییرات | P2 | commit/push |
| P2-4 | هیچ پلن فعالی نیست | ۸ پروژه `done` | نبود goal جدید | اجرای بعدی معلق | P2 | goal/plan جدید |

### ۴٫۳. چرا این‌قدر «خطای اتصال»؟

خطاهای اتصال متعدد، معمولاً یک علت ندارند؛ یک **زنجیره** دارند:

1. **مدل نیست.** هر درخواست مدل به ۴۰۴ می‌خورد (نمونهٔ ثبت‌شده: `18:54:57` با `HTTP 404: model 'qwen3:8b' not found`).
2. **کلاینت‌ها retry می‌کنند.** `Judge.verdict` دو تلاش می‌کند؛ اپ UI هم مدل را دوباره می‌پرسد؛ هر retry یک خطای جدید در لاگ می‌سازد.
3. **guard چک سطحی دارد.** `/api/version` ۲۰۰ است، پس `is_up()` می‌گوید بالا؛ در نتیجه ری‌استارت نمی‌کند یا اگر بکند، مدل را برنمی‌گرداند. پیام `ollama is back` در حالی است که `ollama list` خالی است.
4. **ری‌استارت، اتصال و keep-alive را می‌اندازد.** مدل loadشده unload می‌شود؛ کلاینت‌ها timeout می‌بینند؛ روی ۶GB VRAM بارگذاری مجدد کند/OOM می‌شود (مشاهده: ۳۴ ثانیه در ۱۸:۵۷، ۱۵٫۸ ثانیه در ۱۹:۰۱، ۳٫۷۵ ثانیه در ۱۹:۲۷).
5. **پیکربندی اپ، خطاهای شبه‌اتصال می‌سازد.** provider فعال `anthropic` بدون کلید، و custom provider با `qwen2.5-coder:14b` که نه نصب است نه در ۶GB جا می‌شود. این‌ها auth/404/timeout می‌دهند و کاربر آن را «قطعی اتصال» می‌بیند.
6. **ابر، نویز اضافه می‌کند.** `/api/me` و recommendations و update checker ۴۰۳/۵۰۳ می‌دهند؛ این‌ها به مدل محلی ربطی ندارند، ولی در لاگ شبیه «خطای اتصال» به‌نظر می‌رسند.
7. **پنل، ترافیک مستقیم را نمی‌بیند.** پس کاربر «هیچ فعالیتی» می‌بیند، در حالی که سرور دارد ۴۰۴/۴۰۳ برمی‌گرداند. این یک شکاف observability است، نه یک خطای شبکه.

### ۴٫۴. چه چیزی علت نیست؟

- **کلید DeepSeek / DSH:** `doctor` می‌گوید `[ok] DEEPSEEK_API_KEY: found`؛ این نشست هم روی DSH کار می‌کند. مشکل فعلی، سمت Ollama است.
- **اینترنت:** برای مدل محلی لازم نیست. ۴۰۳های ابری اختیاری‌اند.
- **دیسک:** ۷٫۷۲GB داده موجود است؛ «خرابی» در metadata/path است، نه از دست رفتن blobها.
- **پنل:** پنل با ۱۰۰۵۳ کرش نکرده؛ فقط مرورگر اتصال را بسته است. عدد «آخرین فعالیت ۱۹:۲۷» درست است.

### ۴٫۵. اصلاح درست مخزن مدل (گزینه‌ها با ریسک)

**گزینهٔ A — مسیر واقعی روی C: (پیشنهاد اصلی):**

1. اولاما را کامل ببند (tray → Quit).
2. از `D:\SepehrAI\ollama-models` یک backup بگیر (حداقل `manifests*` و `metadata`).
3. junction `C:\Users\Arash\.ollama\models` را حذف کن (فقط لینک؛ داده D: دست‌نخورده می‌ماند).
4. `C:\Users\Arash\.ollama\models` را به‌عنوان پوشهٔ واقعی بساز.
5. محتویات `D:\SepehrAI\ollama-models` را با `robocopy` به C: منتقل کن (۷٫۷۲GB؛ C: حدود ۲۹GB آزاد دارد).
6. اولاما را باز کن؛ `ollama list` و `/api/tags` را چک کن. اگر خالی بود، `ollama pull qwen3:8b`/`qwen3:4b`.
7. بعد از تأیید، نسخهٔ D: را فقط به‌عنوان backup نگه دار.

**گزینهٔ B — نگه‌داشتن D: با مسیر واقعی و env:**

- `OLLAMA_MODELS=D:\SepehrAI\ollama-models` را در سطح User/System ست کن.
- اپ را از شل/سرویسی اجرا کن که این env را ببیند؛ در `server.log` باید `OLLAMA_MODELS:D:\...` دیده شود.
- اگر اپ همچنان C: را تحمیل کرد، `ollama serve` مستقل با env اجرا کن و سرور داخلی اپ را غیرفعال کن.

**گزینهٔ C — workaround موقت:**

- اجرای اولاما به‌صورت Administrator (ادمین می‌تواند junction را دنبال کند) — موقت و ناخوشایند.
- downgrade به ۰٫۳۵٫۱۵ — پایدار، ولی بدون قابلیت‌های ۰٫۴۰.
- انتظار برای نسخه‌ای از ۰٫۴۰ که PR #18949 در آن ادغام شود.

> در همهٔ گزینه‌ها: **blobها را پاک نکن.** فقط manifest/metadata را جابه‌جا یا بازسازی کن. `ollama rm` فقط وقتی که مطمئنی pull دوباره می‌گیری.

---

## ۵. پاسخ سؤال ۴ — داشبورد زندهٔ DeepSeek × Ollama

### ۵٫۱. تعریف محصول

یک صفحهٔ واحد که سه لایهٔ هم‌زمان را نشان دهد:

1. **نوار مغز (EEG) — «چقدر فکر می‌کند»:** جریان پیوستهٔ فعالیت شناختی هر مدل؛ توکن/ثانیه، نرخ step، tool call، CPU/GPU.
2. **نوار ضربان (ECG) — «چه زمانی و چقدر سنگین کار کرد»:** هر رویداد (داوری، step، خطا) یک QRS؛ ارتفاع = latency/توکن، رنگ = pass/fail/error؛ BPM = نرخ رویداد.
3. **Task Manager — «چه چیزی مصرف می‌شود»:** CPU، RAM، GPU/VRAM، پروسه‌ها؛ حقیقت منابع.

این سه، مکمل‌اند: EEG «حجم فعالیت» را می‌گوید، ECG «ریتم/رویداد» را، Task Manager «هزینه/گلوگاه» را.

### ۵٫۲. نگاشت بصری

| مفهوم | داده | نمایش | معیار |
|---|---|---|---|
| EEG DeepSeek | `outputTokens`، `inputTokens`، step rate | موج بنفش، دو کانال (فکر/ابزار) | ۰–۱۰۰ |
| EEG Ollama | `eval_count`، `prompt_eval_count`، latency | موج فیروزه‌ای | ۰–۱۰۰ |
| ECG | رویدادهای Judge/step | QRS با رنگ verdict | BPM ۰–۱۸۰ |
| Task Manager | CPU/RAM/GPU/VRAM | area chart + gauge | ۰–۱۰۰٪ |
| Token | input/output/cache | شمارنده + نرخ/دقیقه | توکن |
| خطا | ۴۰۴/۴۰۳/timeout | spike قرمز + banner | نرخ خطا |

### ۵٫۳. منابع داده (دقیق)

| منبع | چه می‌دهد | نرخ | ملاحظه |
|---|---|---|---|
| `GET http://127.0.0.1:11434/api/tags` | مدل‌ها، حجم | ۵s | اگر خالی بود، هشدار «مدل ندارد» |
| `GET /api/ps` | مدل‌های loadشده، VRAM، processor | ۱s | ۰ مدل = idle واقعی |
| `GET /api/version` | up/down | ۲s | فقط سرویس؛ به‌تنهایی کافی نیست |
| `POST /api/chat` response | `prompt_eval_count`، `eval_count`، `eval_duration`، `total_duration`، `load_duration` | هر رویداد | باید در `activity.end` ذخیره شود |
| `%LOCALAPPDATA%\Ollama\server.log` | `/api/chat`، ۴۰۴، bad manifest، زمان | tail ۱s | منبع «همهٔ ترافیک» |
| `nvidia-smi` | GPU util، VRAM used/total | ۱s | روی لپ‌تاپ ۶GB |
| Windows counters / `psutil` | CPU، RAM، process CPU/RSS | ۱s | `psutil` نصب نیست؛ افزودن یا `Get-Counter` |
| `logs/ollama-activity.jsonl` | verdict/review + latency | tail ۱s | باید token fields اضافه شود |
| `~/.dsh/sessions/**/session.v4.jsonl.zstd` | `assistant/message.usage` | ۵s decompress | منبع توکن DeepSeek |
| DSH process (`DeepSeek Harness.exe`/`dsh.exe`) | CPU/RSS | ۱s | برای Task Manager |
| `%APPDATA%\AI Desktop\settings.json` | provider فعال | ۳۰s | برای وضعیت پیکربندی |

### ۵٫۴. فرمول‌ها (شفاف و قابل تست)

```text
ds_tps        = Δ outputTokens / Δt
ol_tps        = Δ eval_count / Δt
event_rate    = count(events in last 60s) / 1min
bpm           = 60 / mean(inter-arrival)      # capped 0..180
error_rate    = errors / max(1, requests)
vram_pct      = vram_used_mb / vram_total_mb * 100
pressure      = 0.5*vram_pct + 0.3*cpu_pct + 0.2*ram_pct

activity_ds   = 100 * clamp(
                  0.55*tanh(ds_tps/40) +
                  0.25*tanh(tool_calls/5) +
                  0.20*(cpu_pct/100), 0, 1)

activity_ol   = 0 if ollama down
                else 100 * clamp(
                  0.50*tanh(ol_tps/60) +
                  0.30*tanh(latency_s/10) +
                  0.20*(gpu_pct/100), 0, 1)
```

این اعداد «حقیقت» نیستند؛ یک **مدل نمایشی** هستند. در گزارش باید برچسب «شاخص فعالیت» بخورند، نه «درصد دقت» یا «توکن واقعی». عدد خام (توکن/ثانیه، latency، CPU) همیشه کنار موج نشان داده شود تا قابل راستی‌آزمایی باشد.

### ۵٫۵. قرارداد API پیشنهادی

`GET /api/live` (یا SSE `/api/live/stream`):

```json
{
  "now": 1796667000.0,
  "ollama": {
    "up": true,
    "version": "0.40.19",
    "models": [],
    "loaded": [],
    "cpu_pct": 0.4,
    "rss_mb": 49.5,
    "gpu_pct": 0,
    "vram_used_mb": 0,
    "vram_total_mb": 6144,
    "requests": {"chat": 0, "show": 2, "tags": 12, "errors": 32},
    "last_error": "bad manifest ... qwen3:8b",
    "tokens": {"prompt": 0, "eval": 0},
    "last_verdict": {"ts": "2026-12-07 19:27:21", "verdict": "pass", "latency_s": 3.75}
  },
  "deepseek": {
    "session": "session-d02e...",
    "model": "deepseek-flash",
    "steps": 21,
    "tokens": {"input": 3425, "output": 509, "cache_read": 9344, "total": 13278},
    "cpu_pct": 1.2,
    "rss_mb": 310
  },
  "system": {
    "cpu_pct": 8.4, "ram_used_gb": 12.1, "ram_total_gb": 31.6,
    "gpu_pct": 0, "vram_used_mb": 0, "vram_total_mb": 6144
  },
  "events": [
    {"ts": "...", "kind": "verdict", "model": "qwen3:8b", "ok": true,
     "verdict": "pass", "latency_s": 3.75, "tokens": {"prompt": 900, "eval": 120}}
  ]
}
```

نکته: مقادیر `tokens` تاریخی فعلاً `null` هستند؛ چون رویدادهای قبلی این فیلد را نداشته‌اند. UI باید `null` را «نامشخص» نشان دهد، نه صفر.

### ۵٫۶. معماری

```text
┌────────────────────┐   ┌────────────────────┐   ┌──────────────────┐
│ Ollama API 11434   │   │ server.log         │   │ nvidia-smi       │
│ /tags /ps /chat    │   │ tail + parse       │   │ GPU/VRAM         │
└─────────┬──────────┘   └─────────┬──────────┘   └────────┬─────────┘
          │                        │                       │
          └────────────┬───────────┴───────────┬───────────┘
                       ▼                       ▼
             ┌─────────────────────────────────────────┐
             │ telemetry collector (Python, 1 Hz)      │
             │ - psutil/Get-Counter                    │
             │ - DSH session usage (zstd → Node)       │
             │ - activity.jsonl tail                   │
             │ - ring buffers (60s/5m)                 │
             └──────────────────┬──────────────────────┘
                                │  /api/live  +  SSE
                                ▼
             ┌─────────────────────────────────────────┐
             │ /live  (Canvas, RTL, 60fps)             │
             │ EEG lanes | ECG | Task Manager | feed   │
             └─────────────────────────────────────────┘
```

### ۵٫۷. چیدمان صفحه (wireframe)

```text
┌──────────────────────────────────────────────────────────────────────────────┐
│  پنل زندهٔ فعالیت  DeepSeek × Ollama        [Ollama: بالا/بدون مدل] [DSH] │
│  زمان | حالت: advisor | داور: در دسترس نیست | GPU 0% | RAM 38%             │
├──────────────────────────────────────────────────────────────────────────────┤
│  توکن DeepSeek | توکن Ollama | رویداد/دقیقه | نرخ خطا | VRAM | latency     │
├───────────────────────────────────────────────┬──────────────────────────────┤
│  نوار مغز — DeepSeek (بنفش)                  │  وضعیت مدل‌ها                │
│  ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~  │  qwen3:8b  ✗ نیست           │
│  نوار مغز — Ollama (فیروزه‌ای)               │  qwen3:4b  ✗ نیست           │
│  ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~  │  ─────────────────────────   │
│  نوار ضربان — رویدادها (ECG)                 │  آخرین رویدادها             │
│  ~~~~~╱╲~~~~~~╱╲~~~~~~~~~~~~~~~~~~~~~~~~~~~   │  19:27:21 pass 3.75s       │
│  Task Manager — CPU/RAM/GPU                  │  18:54:57 error 404        │
│  ▓▓▓▓▒▒▒░░░  + process bars                  │  ...                        │
├───────────────────────────────────────────────┴──────────────────────────────┤
│  هشدار: مدل qwen3:8b در مخزن نیست — داور در حالت advisor بی‌صدا skip می‌شود │
└──────────────────────────────────────────────────────────────────────────────┘
```

### ۵٫۸. طراحی بصری

- **رنگ:** پس‌زمینهٔ `#070d18`، کارت `#0f1726`، خط `#1e2b40`؛ DeepSeek `#a78bfa` (بنفش)، Ollama `#2dd4bf` (فیروزه‌ای)، هشدار `#fbbf24`، خطا `#f87171`، موفق `#34d399`.
- **فونت:** Vazirmatn (فارسی) + اعداد لاتین برای خوانایی داشبورد.
- **چیدمان:** RTL برای متن و کارت‌ها؛ محور زمان نمودارها LTR (قدیم→جدید) تا با عادت مانیتورینگ سازگار باشد؛ برچسب‌ها فارسی.
- **حرکت:** موج‌ها با `requestAnimationFrame` و میان‌یابی خطی؛ داده ۱Hz، رسم ۶۰fps؛ بدون کتابخانهٔ خارجی.
- **حالت‌ها:** Healthy / Model Missing / Ollama Down / High Load / Idle. در حالت `Model Missing` موج Ollama صفر و ECG پر از spike قرمز است؛ در `Ollama Down` خط صاف قرمز و شمارندهٔ reconnect.
- **دسترسی:** کنتراست کافی، `aria-label`، احترام به `prefers-reduced-motion`، دکمهٔ Pause.

### ۵٫۹. عملکرد و پایداری

- بافر حلقه‌ای ۳۶۰۰ نقطه (۱ ساعت در ۱Hz)؛ برای نمایش ۶۰s فقط ۶۰ نقطه/کانال.
- SSE با fallback به polling ۱s؛ قطع اتصال → exponential backoff.
- decompress نشست DSH هر ۵s (نه هر ۱s)؛ cache بر اساس mtime/size.
- `nvidia-smi` هر ۱–۲s؛ اگر در دسترس نبود، lane GPU خاموش و پیام «N/A».
- هیچ کلید/توکنی در پاسخ API یا لاگ UI نباشد؛ فقط localhost.
- اگر مدل نیست، UI نباید موج ساختگی نشان دهد؛ باید صادقانه «flat + error» باشد.

### ۵٫۱۰. معیارهای پذیرش

1. در حالت healthy، هر دو موج با نرخ توکن واقعی حرکت کنند و اعداد با `activity.jsonl`/session بخوانند.
2. در حالت model missing، banner قرمز و «۰ مدل» و «judge skipped» دیده شود؛ هیچ موج سبز فریبی نباشد.
3. هر رویداد Judge یک spike با latency/verdict درست بسازد.
4. Task Manager با `nvidia-smi` و `psutil` هم‌خوان باشد (±۵٪).
5. توکن DeepSeek با `assistant/message.usage` جمع بزند.
6. پنل بعد از ۱ ساعت بدون memory leak و با CPU < ۵٪ بماند.
7. قطع/وصل Ollama در < ۳s در UI دیده شود.
8. هیچ درخواستی به بیرون از localhost نرود.

---

## ۶. برنامهٔ اجرا (فازبندی، زمان‌بندی، وابستگی)

| فاز | کار | زمان | خروجی | وابستگی |
|---|---|---|---|---|
| ۰ | ترمیم مسیر/مدل اولاما + پیکربندی اپ | ۴۵–۹۰ دقیقه | `ollama list` غیرخالی؛ `doctor` سبز | backup؛ تصمیم C:/D: |
| ۱ | preflight + guard + وضعیت «unreviewed» | ۱–۲ ساعت | دیگر skip بی‌صدا نداریم | فاز ۰ |
| ۲ | telemetry core + `/api/live` | ۲–۳ ساعت | داده واقعی ۱Hz؛ تست واحد | فاز ۰ |
| ۳ | UI `/live` (EEG/ECG/Task Manager) | ۴–۶ ساعت | صفحهٔ زنده + حالت‌ها | فاز ۲ |
| ۴ | توکن DeepSeek + تاریخچه/هشدار | ۲–۳ ساعت | نرخ توکن و ذخیره‌سازی | فاز ۲ |
| ۵ | hardening، تست e2e، مستندات | ۲ ساعت | پایدار و قابل تحویل | فاز ۳–۴ |

**جمع:** حدود ۱٫۵ تا ۲ روز کاری. فاز ۰ تنها کاری است که «ترکیب» را واقعاً ممکن می‌کند؛ بقیه «دیدن» را ممکن می‌کنند.

---

## ۷. چک‌لیست اصلاحات و توسعه

> نسخهٔ قابل پیگیری و تیک‌زدن: [`docs/CHECKLIST-fixes-and-live-dashboard.md`](CHECKLIST-fixes-and-live-dashboard.md)

### ۷٫۱. P0 — بدون این‌ها ترکیب کار نمی‌کند

- [ ] **P0-1** از `D:\SepehrAI\ollama-models` بکاپ بگیر (حداقل `manifests*` و `metadata`).
- [ ] **P0-2** اولاما را کامل ببند؛ مطمئن شو `ollama.exe serve` و `ollama app.exe` تمام شده‌اند.
- [ ] **P0-3** مسیر مؤثر مدل را اصلاح کن: junction را با پوشهٔ واقعی جایگزین کن (C:) یا `OLLAMA_MODELS=D:\...` را در محیطی که اپ می‌بیند ست کن.
- [ ] **P0-4** در `server.log` تأیید کن `OLLAMA_MODELS` به مسیر واقعی اشاره می‌کند (نه junction).
- [ ] **P0-5** `ollama pull qwen3:8b` (و در صورت نیاز `qwen3:4b`)؛ اگر manifest خراب ماند، `manifests`/`manifests.old` را بکاپ و بازسازی کن؛ blobها را پاک نکن.
- [ ] **P0-6** `ollama list` و `/api/tags` حداقل یک مدل نشان دهند.
- [ ] **P0-7** یک `POST /api/chat` واقعی با `qwen3:8b`/`qwen3:4b` تست کن؛ پاسخ + `eval_count` را ببین.
- [ ] **P0-8** `python -m supervisor doctor --project live-demo` باید `[ok] ollama judge` بدهد.
- [ ] **P0-9** در `settings.json` اپ، provider فعال/کلید DeepSeek را درست کن؛ `activeProvider` را از `anthropic` بردار.
- [ ] **P0-10** در `custom-providers.json` مدل را از `qwen2.5-coder:14b` به `qwen3:4b`/`qwen3:8b` تغییر بده.
- [ ] **P0-11** قبل از هر `run`/`loop`/`plan` یک preflight اجباری `judge.ping()` بگذار؛ اگر مدل نیست، fail-fast یا وضعیت `unreviewed` با هشدار.
- [ ] **P0-12** در `gate.py` حالت advisor را طوری اصلاح کن که «judge unavailable» در خروجی و UI دیده شود، نه فقط در یک فایل.

### ۷٫۲. P1 — پایداری و observability

- [ ] **P1-1** `activity.end` را با `prompt_eval_count`، `eval_count`، `eval_duration`، `total_duration`، `load_duration` گسترش بده.
- [ ] **P1-2** `activity.begin/end` را برای `tick_start`، `checks_failed`، `judge_skipped`، `model_missing` هم صدا بزن.
- [ ] **P1-3** `guard.is_up` را به `/api/tags` + وجود مدل تغییر بده؛ backoff و cooldown اضافه کن.
- [ ] **P1-4** guard را از relaunch بی‌قید منع کن: اگر `ollama app.exe`/`ollama.exe` زنده است، فقط وضعیت را ثبت کن.
- [ ] **P1-5** فقط یک مدیر برای اولاما: یا اپ، یا guard، نه هر دو.
- [ ] **P1-6** `supervisor/telemetry.py` بساز: نمونه‌گیری ۱Hz از `/tags`، `/ps`، `nvidia-smi`، CPU/RAM، `server.log` tail.
- [ ] **P1-7** `GET /api/live` و `GET /api/live/stream` (SSE) را به پنل اضافه کن.
- [ ] **P1-8** `server.log` را tail کن و شمارندهٔ `/api/chat`، `/api/show`، ۴۰۴، bad manifest را نگه دار.
- [ ] **P1-9** نشست DSH را با `zstd_dump.js` یا `zstandard` بخوان و `assistant/message.usage` را استخراج کن.
- [ ] **P1-10** یک proxy اختیاری `11435` برای همهٔ کلاینت‌های اولاما بساز تا token count همهٔ درخواست‌ها ثبت شود.
- [ ] **P1-11** `panel.log` را برای `ConnectionAbortedError` تمیز کن (`BrokenPipeError` را بگیر).
- [ ] **P1-12** در UI حالت‌های `Model Missing`/`Ollama Down`/`High Load`/`Idle` را با داده واقعی پیاده کن.

### ۷٫۳. P2 — تجربهٔ کاربری و توسعهٔ بعدی

- [ ] **P2-1** `/live` را در boot باز کن؛ `/` قدیمی را برای سازگاری نگه دار.
- [ ] **P2-2** دکمهٔ Pause/Resume، بازهٔ ۱m/5m/15m، و export CSV/JSON.
- [ ] **P2-3** هشدارها: VRAM > ۹۰٪، error rate > ۲۰٪، judge missing، latency > ۳۰s.
- [ ] **P2-4** تاریخچه در SQLite/JSONL با retention (مثلاً ۷ روز).
- [ ] **P2-5** هزینهٔ تخمینی DeepSeek (input/output/cache) و «هزینهٔ محلی = ۰» برای Ollama.
- [ ] **P2-6** responsive/a11y؛ `prefers-reduced-motion`.
- [ ] **P2-7** تست‌ها: parser، فرمول‌ها، SSE disconnect، حالت بدون مدل.
- [ ] **P2-8** مستندسازی `docs/LIVE-DASHBOARD.md` و به‌روزرسانی README.
- [ ] **P2-9** commit/push تغییرات AI Desktop (۳ کامیت جلو + ۱۰ فایل).
- [ ] **P2-10** یک `goal.md`/`plan` جدید برای ادامهٔ کار بساز (پروژه‌های فعلی done هستند).

### ۷٫۴. تست پذیرش (Definition of Done)

- [ ] `ollama list` ≥ ۱ مدل؛ `doctor` سبز؛ `POST /api/chat` پاسخ می‌دهد.
- [ ] پنل در حالت healthy دو موج واقعی + ECG + Task Manager را نشان می‌دهد.
- [ ] در حالت model missing، banner و «۰ مدل» و «judge skipped» درست است.
- [ ] هر رویداد Judge یک spike با latency/verdict درست دارد.
- [ ] توکن DeepSeek با session sum هم‌خوان است.
- [ ] CPU پنل < ۵٪ در ۱ ساعت؛ بدون leak.
- [ ] قطع/وصل Ollama در < ۳s دیده می‌شود.
- [ ] هیچ درخواست خارجی/سکرت در UI نیست.

---

## ۸. سه اقدام فوری (همین امروز)

1. **مسیر مدل را ثابت کن.** قبل از هر `pull`، مطمئن شو `server.log` مسیر واقعی (نه junction) را نشان می‌دهد. این تنها کاری است که ۴۰۴ها را ریشه‌کن می‌کند.
2. **Preflight را اجباری کن.** اگر مدل نیست، `run`/`loop` نباید بی‌صدا ادامه دهد؛ باید با پیام روشن متوقف شود.
3. **پنل را از «دفتر داوری» به «telemetry» ارتقا بده.** اول `server.log` و token fields، بعد UI. بدون دادهٔ واقعی، نمودار زیبا فقط تزئین است.

---

## ۹. تصمیم‌هایی که باید بگیری

| تصمیم | گزینه‌ها | پیشنهاد |
|---|---|---|
| مسیر مدل | C: واقعی / D: واقعی + env | C: واقعی (سازگار با اپ؛ ۲۹GB آزاد) |
| مدل داور | qwen3:4b / qwen3:8b | ۴b برای روزمره؛ ۸b فقط در حالت آزاد |
| پورت داشبورد | `/live` روی ۸۷۷۱ / پورت جدا ۸۷۷۲ | `/live` روی ۸۷۷۱ (یک پنل) |
| دامنهٔ token | فقط Judge / همهٔ کلاینت‌ها | همهٔ کلاینت‌ها با proxy ۱۱۴۳۵ |
| حالت داور | advisor / gate | advisor + هشدار اجباری (نه gate سخت) |

---

## ۱۰. پیش‌نمایش طراحی

فایل تعاملی: [`docs/live-dashboard-mockup.html`](live-dashboard-mockup.html)  
اسکرین‌شات طراحی (سناریوی سلامت): [`docs/img/live-dashboard-preview.png`](img/live-dashboard-preview.png)  
اسکرین‌شات وضعیت فعلی (مدل گم‌شده): [`docs/img/live-dashboard-missing.png`](img/live-dashboard-missing.png)

> پیش‌نمایش با دادهٔ شبیه‌سازی‌شده است و صریحاً برچسب «Simulation» دارد؛ نسخهٔ واقعی از `/api/live` و SSE می‌خواند. سناریوهای «سلامت»، «مدل گمشده» و «بار سنگین» در صفحه قابل تغییرند.

---

## ۱۱. منابع

**داخلی:**

- [`supervisor/activity.py`](../supervisor/activity.py#L29-L48) — تنها نقطهٔ ثبت رویداد
- [`supervisor/ollama.py`](../supervisor/ollama.py#L95-L188) — `ask`/`verdict`؛ بدون token fields
- [`supervisor/guard.py`](../supervisor/guard.py#L36-L79) — health check سطحی
- [`supervisor/gate.py`](../supervisor/gate.py#L22-L28) — advisor بی‌صدا
- [`supervisor/loop.py`](../supervisor/loop.py#L88-L147) — Judge فقط با `machine_ok`
- [`supervisor/ollama_panel.py`](../supervisor/ollama_panel.py#L96-L103) — endpointهای پنل
- [`logs/ollama-activity.jsonl`](../logs/ollama-activity.jsonl) — ۸ رویداد
- [`logs/guard.log`](../logs/guard.log) — ۷ ری‌استارت
- [`logs/panel.log`](../logs/panel.log) — ۱۰۰۵۳های مرورگر

**خارجی:**

- [Ollama PR #18949 — manifest: find models through Windows junctions and volume mount points](https://github.com/ollama/ollama/pull/18949)
- [The Geek Page — Fix Ollama “Untrusted Mount Point” Manifest Error on Windows 11](https://thegeekpage.com/fix-ollama-untrusted-mount-point-manifest-error-on-windows-11/)
- [Ollama Issue #13885 — corrupt manifests detected](https://github.com/ollama/ollama/issues/13885)

---

**جمع‌بندی نهایی:** مشکل اصلی «شبکه» نیست؛ «مدل» است. تا وقتی `ollama list` خالی است، هر نمودار و هر پنلی فقط نبودِ مدل را با زیبایی بیشتری نشان می‌دهد. اول مسیر/مدل را برگردان، بعد داشبورد را بساز.
