# چک‌لیست اجرایی — اصلاح اولاما و توسعهٔ داشبورد زنده

**نسخه:** ۱٫۰ · **تاریخ:** ۲۰۲۶-۱۲-۰۷ · **مرجع تحلیل:** [`REPORT-ollama-live-dashboard.md`](REPORT-ollama-live-dashboard.md)

> هر آیتم وقتی «انجام‌شده» است که معیار پذیرش همان ردیف قابل اثبات باشد. وضعیت‌ها: `[ ]` انجام‌نشده، `[~]` در جریان، `[x]` انجام‌شده.

---

## فاز ۰ — بازگرداندن مدل (P0، ۴۵–۹۰ دقیقه)

| # | کار | معیار پذیرش | وضعیت |
|---|---|---|---|
| 0.1 | بکاپ از `D:\SepehrAI\ollama-models` (حداقل `manifests*` و `metadata`) | یک کپی سالم با تاریخ مشخص | [x] |
| 0.2 | بستن کامل `ollama app.exe` و `ollama.exe serve` | هیچ پروسه‌ای روی 11434 نماند | [x] |
| 0.3 | حذف junction `C:\Users\Arash\.ollama\models` (فقط لینک) | `Get-Item` دیگر `LinkType: Junction` ندهد | [x] |
| 0.4 | ساخت پوشهٔ واقعی `C:\Users\Arash\.ollama\models` | پوشهٔ معمولی، بدون reparse point | [x] |
| 0.5 | انتقال داده با `robocopy` از D: به C: | حجم ≈ ۷٫۷۲GB؛ صفر خطا | [x] |
| 0.6 | تأیید مسیر مؤثر در `server.log` | `OLLAMA_MODELS:C:\Users\Arash\.ollama\models` و بدون `bad manifest` | [x] |
| 0.7 | `ollama pull qwen3:8b` (و در صورت نیاز `qwen3:4b`) | خروجی موفق؛ بدون دانلود کامل ۵GB در صورت وجود blob | [x] |
| 0.8 | `ollama list` و `/api/tags` | حداقل یک مدل با نام `qwen3:8b`/`qwen3:4b` | [x] |
| 0.9 | یک `POST /api/chat` واقعی | پاسخ ۲۰۰ + `eval_count > 0` | [x] |
| 0.10 | `doctor --project live-demo` | `[ok] ollama judge` | [x] |
| 0.11 | پیکربندی AI Desktop: provider + کلید | `settings.json` provider فعال؛ `activeProvider` معتبر | [ ] |
| 0.12 | `custom-providers.json`: مدل ۴b/۸b | مدل نصب‌شده و در ۶GB قابل اجرا | [x] |


> **اجرا شد (۲۰۲۶-۱۲-۰۷، ۲۳:۱۵):** موارد ۰٫۱ تا ۰٫۱۰ و ۰٫۱۲ انجام شدند. مورد ۰٫۷ (`pull`) لازم نشد، چون manifestها با مسیر واقعی مستقیماً خوانده شدند. مورد ۰٫۱۱ (کلید DeepSeek در اپ) باقی است.

**اگر 0.6 سبز نشد:** گزینهٔ B (نگه‌داشتن D: با `OLLAMA_MODELS` در محیطی که اپ می‌بیند) یا گزینهٔ C (admin/downgrade 0.35.15) را اجرا کن. `pull` تنها کافی نیست.

---

## فاز ۱ — جلوگیری از skip بی‌صدا (P0، ۱–۲ ساعت)

| # | کار | معیار پذیرش | وضعیت |
|---|---|---|---|
| 1.1 | preflight `judge.ping()` در `run`/`loop`/`plan` | با مدل غایب، اجرا با پیام روشن متوقف/علامت‌گذاری شود | [x] |
| 1.2 | وضعیت `unreviewed` در state و `NEXT-ACTION.md` | در خروجی و UI دیده شود | [x] |
| 1.3 | هشدار `judge_unavailable` در `gate.py` | فقط یک یادداشت غیرمسدودکننده نباشد؛ بنر/فیلد وضعیت داشته باشد | [x] |
| 1.4 | اصلاح `guard.is_up` به `/api/tags` + مدل | با مدل غایب، guard «سالم» نگوید | [x] |
| 1.5 | backoff/cooldown در guard | حداکثر یک ری‌استارت در بازهٔ N دقیقه | [x] |
| 1.6 | جلوگیری از relaunch وقتی پروسهٔ اپ زنده است | no-op + ثبت وضعیت | [x] |
| 1.7 | فقط یک مدیر اولاما | guard یا اپ، نه هر دو | [x] |
| 1.8 | تست واحد برای preflight/guard/advisor | `python -m unittest` سبز | [x] |

---


> **فاز ۱ اجرا شد (۲۰۲۶-۱۲-۰۷، ۲۳:۵۵):** preflight + `unreviewed` + guard جدید + ۳۱ تست سبز. جزئیات: `PHASE1-RESULT-2026-12-07.md`.

## فاز ۲ — Telemetry core (P1، ۲–۳ ساعت)

| # | کار | معیار پذیرش | وضعیت |
|---|---|---|---|
| 2.1 | افزودن `prompt_eval_count`/`eval_count`/`eval_duration`/`total_duration`/`load_duration` به `activity.end` | رویداد جدید شامل token fields | [x] |
| 2.2 | ثبت `tick_start`/`checks_failed`/`judge_skipped`/`model_missing` | حتی بدون Judge، رویداد دیده شود | [x] |
| 2.3 | ساخت `supervisor/telemetry.py` | نمونهٔ ۱Hz از `/tags`، `/ps`، `server.log`، CPU/RAM، GPU | [x] |
| 2.4 | `GET /api/live` | JSON مطابق قرارداد گزارش | [x] |
| 2.5 | `GET /api/live/stream` (SSE) + fallback | قطع/وصل بدون خطای کنسول | [x] |
| 2.6 | tail کردن `server.log` | شمارندهٔ chat/show/404/bad manifest | [x] |
| 2.7 | خواندن usage نشست DSH | جمع `input/output/cache/total` با session | [x] |
| 2.8 | proxy اختیاری 11435 | token count همهٔ کلاینت‌ها ثبت شود | [x] |
| 2.9 | تست parser و فرمول‌ها | پوشش حالت خالی/خراب/مدل غایب | [x] |

---


> **فاز ۲ اجرا شد (۲۰۲۶-۱۲-۰۸، ۰۰:۳۰):** token fields، telemetry، server-log، DSH usage، `/api/live` و SSE پیاده شدند؛ ۳۵ تست سبز. جزئیات: `PHASE2-RESULT-2026-12-08.md`. مورد ۲٫۸ (proxy) اختیاری و باقی است.

## فاز ۳ — رابط زنده (P1، ۴–۶ ساعت)

| # | کار | معیار پذیرش | وضعیت |
|---|---|---|---|
| 3.1 | صفحهٔ `/live` با چیدمان سه‌لایه | EEG + ECG + Task Manager در یک صفحه | [x] |
| 3.2 | دو کانال EEG (DeepSeek/Ollama) | نرخ توکن و شاخص فعالیت واقعی | [x] |
| 3.3 | ECG رویدادمحور | هر Judge یک spike با latency/verdict درست | [x] |
| 3.4 | Task Manager | CPU/RAM/GPU/VRAM با `nvidia-smi`/`psutil` | [x] |
| 3.5 | KPIها و شمارندهٔ توکن | با دادهٔ واقعی هم‌خوان | [x] |
| 3.6 | حالت‌های Healthy/Missing/Down/High Load | بنر و ظاهر درست، بدون دادهٔ فریبنده | [x] |
| 3.7 | Pause/بازهٔ ۱m/5m/15m | بدون memory leak | [x] |
| 3.8 | Export CSV/JSON | فایل قابل بازکردن | [x] |
| 3.9 | RTL/a11y/responsive | کنتراست و ناوبری کیبورد | [x] |

---


> **فاز ۳ اجرا شد (۲۰۲۶-۱۲-۰۸، ۰۰:۵۰):** صفحهٔ `/live` روی `/api/live` واقعی، سه‌لایه، بازهٔ ۱/۵/۱۵ دقیقه، export و حالت‌ها. اسکرین‌شات: `docs/img/live-real.png`. جزئیات: `PHASE3-RESULT-2026-12-08.md`.

## فاز ۴ — پایداری و تحویل (P1/P2، ۲–۳ ساعت)

| # | کار | معیار پذیرش | وضعیت |
|---|---|---|---|
| 4.1 | هشدار VRAM > ۹۰٪ / error > ۲۰٪ / latency > ۳۰s | نوتیفیکیشن در UI | [x] |
| 4.2 | تاریخچه در SQLite/JSONL | retention ۷ روز | [x] |
| 4.3 | هزینهٔ تخمینی DeepSeek | نمایش input/output/cache | [x] |
| 4.4 | `panel.log` بدون `ConnectionAbortedError` | `BrokenPipeError` مدیریت شود | [x] |
| 4.5 | تست e2e | healthy + missing + down | [x] |
| 4.6 | مستندات `docs/LIVE-DASHBOARD.md` | راه‌اندازی و API | [x] |
| 4.7 | commit/push تغییرات AI Desktop | ۳ کامیت جلو + ۱۰ فایل تمیز | [x] |
| 4.8 | goal/plan جدید | پروژهٔ فعال با چک ماشینی | [ ] |

---


> **فاز ۴ اجرا شد (۲۰۲۶-۱۲-۰۸، ۰۱:۰۵):** هشدارها، SQLite history با retention ۷ روز، cost تخمینی، ۴ تست e2e و مستندات. ۴۴ تست سبز. AI Desktop و این مخزن commit/push شدند. جزئیات: `PHASE4-RESULT-2026-12-08.md`.


## فاز ۵ — باقی‌مانده (۲۰۲۶-۱۲-۰۸)

| # | کار | معیار پذیرش | وضعیت |
|---|---|---|---|
| 5.1 | proxy توکن‌شمار `11435` | native/OpenAI، stream/non-stream؛ ادغام با activity | [x] |
| 5.2 | SSE در UI + fallback | صفحه «زنده · SSE»؛ قطع → polling | [x] |
| 5.3 | حذف بنر خطای قدیمی | فقط آخرین رویداد خطا بنر می‌سازد | [x] |
| 5.4 | تست proxy | ۵ تست parser/log | [x] |
| 5.5 | soak یک‌ساعته | ۳۶۰۰ نمونه، ۰ خطا، بدون نشتی | [x] |
| 5.6 | کلید DeepSeek در AI Desktop | ذخیره با safeStorage؛ activeProvider=deepseek؛ hasKey=true | [x] |
| 5.7 | نبض مستقیم 11434 + watchdog | server_requests/BPM=2؛ guard هر ۶۰s | [x] |


## تست پذیرش نهایی

- [ ] `ollama list` ≥ ۱ مدل؛ `doctor` سبز؛ `POST /api/chat` پاسخ می‌دهد.
- [ ] پنل در حالت healthy دو موج واقعی + ECG + Task Manager دارد.
- [ ] در حالت model missing، بنر و «۰ مدل» و «judge skipped» درست است.
- [ ] هر رویداد Judge یک spike با latency/verdict درست دارد.
- [ ] توکن DeepSeek با session sum هم‌خوان است.
- [ ] CPU پنل < ۵٪ در ۱ ساعت؛ بدون leak.
- [ ] قطع/وصل Ollama در < ۳s دیده می‌شود.
- [ ] هیچ درخواست خارجی/سکرت در UI نیست.

---

## تصمیم‌های باز

| تصمیم | گزینه | پیشنهاد |
|---|---|---|
| مسیر مدل | C: واقعی / D: واقعی + env | C: واقعی |
| مدل داور | ۴b / ۸b | ۴b روزمره، ۸b آزاد |
| پورت داشبورد | `/live` روی ۸۷۷۱ / ۸۷۷۲ | `/live` روی ۸۷۷۱ |
| دامنهٔ token | Judge / همهٔ کلاینت‌ها | همه با proxy 11435 |
| حالت داور | advisor / gate | advisor + هشدار اجباری |
