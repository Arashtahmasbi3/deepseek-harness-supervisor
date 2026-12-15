# ناظر پروژه (Supervisor)

یک اتوماسیون که **هدف** را به **مراحل قابل اندازه‌گیری** می‌شکند و مرحله‌به‌مرحله
اجرا، بررسی و ثبت می‌کند. اجرای کار با **DeepSeek (هارنس)** و بازبینی محلی با
**Ollama** است — ولی **کنترل دستِ کد است، نه مدل**.

**وضعیت شواهد:** گزارش‌های QA و فازها را با [`docs/BASELINE-EVIDENCE-MATRIX.md`](docs/BASELINE-EVIDENCE-MATRIX.md) بخوانید. `main` روی `f4b8a0c` است؛ اصلاحات `fix/review-2` محلی‌اند و تا push/merge نباید وضعیت منتشرشده تلقی شوند. Windows CI فقط تنظیم شده و هنوز اجرای تأییدشده ندارد.

```
goal.md → plan.json (شکستن هدف + دروازهٔ پوشش جنبه‌ها)
        → اجرای هر مرحله (هارنس یا عامل بیرونی)
        → چک ماشینی (دروازهٔ اصلی)
        → اولاما (مشاور/داور با وتوی confidence بالا)
        → git commit + NEXT-ACTION
```

## ۱. راه‌اندازی سریع (یک‌کلیک)

دابل‌کلیک روی `web.cmd` — همه‌چیز خودکار بالا می‌آید:

```
[1/8] میزبان‌های خارجی DSH را دست نمی‌زند؛ فقط پردازش‌های ثبت‌شدهٔ خودش را مدیریت می‌کند
[2/8] اولاما و مدل داور (qwen3:4b) را چک/روشن می‌کند
[3/8] guard را در حالت watch روشن می‌کند (توقف با logs/guard.pause)
[4/8] sync را روشن می‌کند
[5/8] ناظر خودکار پروژه‌ها (watch) را روشن می‌کند
[6/8] proxy توکن‌شمار را روی ۱۱۴۳۵ بالا می‌آورد
[7/8] پنل فعالیت را روی ۸۷۷۱ بالا می‌آورد
[8/8] نسخهٔ وب را بالا می‌آورد و URL توکندار را باز می‌کند
```

اگر خودت می‌خواهی اولاما را دستی خاموش کنی، `python -m supervisor guard --pause` بزن؛
بعداً `--resume`. برای خاموش‌کردن کامل ناظر خودکار، `boot --no-guard --no-watch`.

> `boot` دیگر میزبان‌های DSH را نمی‌کشد؛ اما همچنان دو میزبان روی یک `DSH_HOME`
> می‌توانند لاگ سشن را خراب کنند. قبل از `web.cmd` مطمئن شو میزبان دیگری با همان
> home باز نیست (یا از `DSH_HOME` جدا استفاده کن).

**Scheduler (opt-in):** `boot` به‌صورت پیش‌فرض فقط `watch` را بالا می‌آورد؛ برای اجرای
خودکار صف از `python -m supervisor boot --scheduler` یا `scheduler --watch` استفاده کن.
`watch` فقط داوری می‌کند و هیچ پروژه‌ای را اجرا نمی‌کند؛ `scheduler` اجرا را انجام می‌دهد.
صف در `logs/scheduler.json` پایدار است و بعد از restart بازیابی می‌شود.

**Goal → Approval → Plan:** مسیر جدید با یک هدف طبیعی شروع می‌شود و تا تأیید صریح
Goal و Plan هیچ کدی اجرا نمی‌شود:

```powershell
python -m supervisor intake --text "یک ابزار جمع دو عدد بساز؛ بدون کتابخانه خارجی؛ تست داشته باشد."
python -m supervisor approve --project <name> --goal
python -m supervisor plan --project <name>
python -m supervisor approve --project <name> --plan
python -m supervisor run --project <name>
```

`goal.md` و نسخه‌های Goal/Plan زیر `projects/<name>/state/versions/` ذخیره می‌شوند.
دروازهٔ تأیید در `run`، `loop` و `scheduler enqueue` اعمال می‌شود. پروژه‌های قدیمی
که فایل mission ندارند مثل قبل با goal/plan دستی کار می‌کنند.

**Producer ارتباط دوطرفه:** `agent` روی SDK رسمی DSH (`dsh --profile sdk`, JSON-RPC)
کار می‌کند؛ Task با mission/task/session/revision/correlation در صف SQLite ثبت می‌شود و
پاسخ/ACK با همان Task به Supervisor برمی‌گردد. برای اجرای `Supervisor` از همین لایه،
`executor.mode` را در `config.json` روی `"agent"` بگذار (پیش‌فرض `dsh` headless است):

```powershell
python -m supervisor agent --capabilities
python -m supervisor agent --project healthcheck --dispatch "Task..." --producer dsh
python -m supervisor agent --session session-... --message "اصلاح کن..."
```

جزئیات: [`docs/PHASE5-SDK-COMPAT.md`](docs/PHASE5-SDK-COMPAT.md) و
[`docs/PHASE5-RESULT-2026-12-09.md`](docs/PHASE5-RESULT-2026-12-09.md).

**Closed-loop correction:** برای missionهای جدید `correction.enabled=true` است؛ در
پروژه‌های قدیمی آن را در `config.json` فعال کن. `Supervisor.run` پس از شکست مرحله،
Issue/Revision می‌سازد، آن را به Producer می‌دهد، تست‌ها و diff/scope را دوباره
می‌سنجد و در صورت عدم پیشرفت `ESCALATION.md` می‌سازد:

```powershell
python -m supervisor correct --project <p> --step <s> --max-attempts 3
python -m supervisor issues --project <p>
python -m supervisor revisions --project <p>
```

گزارش: [`docs/PHASE6-RESULT-2026-12-09.md`](docs/PHASE6-RESULT-2026-12-09.md).

**TestOrchestrator:** پروفایل پروژه و فایل‌های تغییرکرده تعیین می‌کنند کدام Unit/Integration/API/E2E/Browser/Visual/Security/Load اجرا شود؛ خروجی در `state/test-runs/<run>/report.{json,md}` با screenshot/video/console/network evidence ذخیره می‌شود:

```powershell
python -m supervisor test --project <p> --step <s>
python -m supervisor test --project <p> --files "styles/main.css,api/routes.py"
```

گزارش: [`docs/PHASE7-RESULT-2026-12-09.md`](docs/PHASE7-RESULT-2026-12-09.md).

**Security/Release:** فرمان‌ها با Allowlist و Sandbox (Job Object + Proxy-dead/Docker) اجرا می‌شوند، Secretها از env حذف می‌شوند و Release به‌صورت Branch/Commit با Quality Gate انجام می‌شود؛ Push/Merge/Deploy خودکار ممنوع است:

```powershell
python -m supervisor release --project <p> --prepare --task t1 --revision r1
python -m supervisor release --project <p> --commit "fix" --step s1 --task t1 --revision r1
python -m supervisor release --project <p> --approve-hash <full-commit-sha>
python -m supervisor release --project <p> --rollback <release-id> --approve
```

گزارش: [`docs/PHASE8-RESULT-2026-12-09.md`](docs/PHASE8-RESULT-2026-12-09.md).

**Multi-agent (P2):** Reviewerهای تخصصی (Security/UI/Architecture/Test) با Evidence،
Board با وتوی امنیت/تست و مدیریت اختلاف؛ انتخاب Producer بر اساس قابلیت + عملکرد؛
بودجه و گزارش دوره‌ای؛ Prompt نسخه‌دار با فعال‌سازی صریح:

```powershell
python -m supervisor team --project <p> --step <s>
python -m supervisor performance --days 30 --rank
python -m supervisor budget --project <p>
python -m supervisor prompts --project <p> --name planner --optimize "missing acceptance"
```

گزارش: [`docs/PHASE9-RESULT-2026-12-09.md`](docs/PHASE9-RESULT-2026-12-09.md).

**قفل اجرا:** `run`، `loop` و `watch` برای هر پروژه یک قفل بین‌پردازه‌ای
(`.supervisor-lock` + lease/heartbeat) می‌گیرند؛ اجرای هم‌زمان دو مسیر روی یک پروژه
رد می‌شود. پروژه‌های مستقل می‌توانند هم‌زمان اجرا شوند. وضعیت busy در
`state.json` ثبت می‌شود و قفل با بررسی PID + زمان شروع پردازش، بازیابی می‌شود.

معادل دستی:

```powershell
cd "C:\Users\Arash\Desktop\ollama otumasion"
$env:PYTHONIOENCODING = "utf-8"
python -m supervisor boot --port 3080     # اولاما + guard + sync + مرورگر
python -m supervisor web  --port 3080     # فقط رابط وب (بدون watcherها)
```

کلید DeepSeek در `.env` کنار همین README است (در `.gitignore`؛ کامیت نمی‌شود).
الگوی متغیرها در `.env.example` است.

## ۲. فرمان‌ها

| فرمان | کار |
|---|---|
| `boot` | راه‌اندازی کامل: اولاما + guard + sync + مرورگر |
| `web` | فقط رابط وب با URL توکندار |
| `run --project X` | اجرای کامل یک پروژه تا پایان (runner خودش کار را اجرا می‌کند) |
| `loop --project X` | یک «tick»: بررسی مرحلهٔ بعد + چک + داوری + کامیت (کار را عاملِ بیرونی انجام داده) |
| `plan --project X` | شکستن هدف به فاز/مرحله/چک + بازرسی پوشش جنبه‌ها (فقط draft؛ نیاز به تأیید) |
| `intake` | دریافت هدف طبیعی، ساخت mission/Goal، سؤال تکمیلی و version |
| `approve --project X --goal/--plan` | تأیید صریح Goal/Plan؛ دروازهٔ اجرا |
| `init --project X` | ساخت اسکلت پروژهٔ جدید |
| `validate --project X` | بررسی درستی `plan.json` |
| `status --project X` | وضعیت فعلی پروژه |
| `docs --project X` | ساخت/به‌روزرسانی مستر پرامپت، تاریخچه، چک‌لیست |
| `doctor --project X` | بررسی آمادگی سیستم (اولاما، مسیرها، فایل‌ها) |
| `guard` | زنده نگه داشتن اولاما (چک `/api/tags` + مدل؛ `--model qwen3:4b`) |
| `guard --pause` / `--resume` | توقف/فعال‌سازی موقت ری‌استارت خودکار (فایل `logs/guard.pause`) |
| `watch` | ناظر خودکار: هر پروژهٔ دارای مرحلهٔ باز را پس از settle داوری می‌کند |
| `scheduler` | صف/زمان‌بند مستقل اجرای پروژه‌ها (`--enqueue`، `--once`، `--watch`، pause/resume/cancel) |
| `agent` | ارتباط دوطرفه با Producer: dispatch/پیام جدید/status/cancel/recover (DSH SDK) |
| `correct` | چرخهٔ خودکار Issue → Revision → Producer → Verify → Reviewer |
| `test` | TestOrchestrator: انتخاب تست‌های مرتبط + Regression + گزارش |
| `release` | Branch/Commit/Rollback با کیفیت‌سنجی و بدون Push/Merge/Deploy خودکار |
| `team` | ReviewBoard تخصصی (Security/UI/Architecture/Test) + مدیریت اختلاف |
| `performance` | نرخ موفقیت/Revision/هزینهٔ Agentها + گزارش دوره‌ای |
| `budget` | وضعیت بودجهٔ توکن/هزینه |
| `prompts` | نسخه‌ها، ارزیابی و بهبود Prompt با فعال‌سازی صریح |
| `issues` / `revisions` | مشاهدهٔ Issueها و Revision Requestهای پروژه |
| `health` | تست سرتاسری DSH → ناظر → Ollama (خروجی ۰ = سالم) |
| `rebuild-usage` | بازسازی آمار توکن پروژه‌ها از Sessionهای DSH + migration تاریخچه (`--apply`) |
| `sync` / `sync-all` | همگام‌سازی تاریخچهٔ سشن‌ها با فایل‌های پروژه |
| `panel` | پنل زنده + `/api/projects` + `/api/live?project=...` + SSE |
| `proxy` | proxy توکن‌شمار روی `11435` برای همهٔ کلاینت‌های Ollama |

### پنل زندهٔ فعالیت

```powershell
python -m supervisor panel --port 8771
```

اگر `SUPERVISOR_PANEL_READ_TOKEN` تنظیم شود، `/api/projects`، `/api/live`،
`/api/live/stream`، `/activity` و `/status` فقط با `X-Panel-Token` یا `?token=`
پاسخ می‌دهند؛ UI توکن را از `?token=` می‌گیرد و در localStorage نگه می‌دارد.

- `http://127.0.0.1:8771/` — جدول رویدادهای داور
- `http://127.0.0.1:8771/live` — داشبورد زنده + انتخاب پروژه: EEG، ECG، Task Manager، KPI، وضعیت Producer/Judge و export
- `http://127.0.0.1:8771/api/projects` — وضعیت واقعی هر پروژه از `state.json` + Session/usage همان پروژه
- `http://127.0.0.1:8771/api/live?project=X&seconds=60` — snapshot همان پروژه (بدون project هیچ Sessionی نمایش داده نمی‌شود)
- `http://127.0.0.1:8771/api/live/stream?project=X` — SSE یک‌ثانیه‌ای
- `http://127.0.0.1:11435` — proxy توکن‌شمار برای همهٔ کلاینت‌ها

راهنمای کامل و تاریخچه/هزینه: [`docs/LIVE-DASHBOARD.md`](docs/LIVE-DASHBOARD.md).

> **دقت داده:** مصرف DeepSeek فقط از `state.dsh_session` همان پروژه خوانده می‌شود؛ نه از جدیدترین فایل `.dsh`.
> usage در DSH v4 به‌ازای هر step است و جمع stepهای unique = total session. ردیف‌های قدیمی SQLite که
> قابل بازسازی نبودند `legacy-unverified` (و در نمودار `NULL`) هستند. برای بازسازی آمار state از Sessionها:

```powershell
python -m supervisor rebuild-usage --apply
```

گزارش migration/اختلاف در `logs/usage-rebuild-*.md` نوشته می‌شود و قبل از هر تغییر backup می‌گیرد.

برای متریک‌های پروسه‌ها، `psutil` را از `requirements.txt` نصب کن. بدون آن، پنل کار می‌کند ولی CPU/RSS پروسه‌ها صفر می‌شود. Node.js برای خواندن usage نشست DSH لازم است (از قبل در پروژه استفاده می‌شود).

### تفاوت `run` و `loop`

- **`run`** = مسیر خودکار: runner در هر مرحله خودش هارنس (dsh headless) را صدا می‌زند
  تا کار انجام شود، بعد بررسی و داوری و کامیت می‌کند.
- **`loop`** = مسیر نیمه‌خودکار: فرض می‌کند کارِ مرحله **از قبل** توسط یک عامل
  (مثلاً خودِ تو در چت) انجام شده؛ فقط بررسی و داوری و کامیت می‌کند و دستور مرحلهٔ
  بعد را می‌نویسد.

### ناظر خودکار (`watch`) و تست سلامت (`health`)

`watch` همان `loop` را به یک ناظر پس‌زمینه تبدیل می‌کند:

- فقط پروژه‌هایی را می‌بیند که مرحلهٔ باز (نه `passed` و نه `blocked`) دارند.
- تا وقتی فایل‌های workspace تغییر نکرده و `settle` تمام نشده، داوری نمی‌کند؛
  بنابراین نیمه‌کارهٔ یک عامل را به‌عنوان تلاشِ شکست‌خورده ثبت نمی‌کند.
- اگر داور بالا نباشد، tick نمی‌زند (مرحله را بی‌دلیل `unreviewed` نمی‌کند) و
  بعد از برگشتن داور دوباره امتحان می‌کند.
- یک fingerprint را حداکثر یک‌بار داوری می‌کند.

`health` یک تست واقعی سرتاسری است: اولاما/مدل را چک می‌کند، یک فایل را با
`dsh --profile headless` می‌سازد، چک ماشینی را اجرا می‌کند، داور محلی حکم JSON
می‌دهد و همان رویداد را در activity و `/api/live` بررسی می‌کند. مسیر منفی
(داور خاموش باید رد شود) هم تست می‌شود:

```powershell
python -m supervisor health --model qwen3:4b
python -m supervisor health --json          # خروجی ماشین‌خوان
```

## ۳. اجزای اصلی

| فایل | کار |
|---|---|
| `supervisor/planner.py` | شکستن هدف با DeepSeek + نقد اولاما + دروازهٔ پوشش ۸ جنبه |
| `supervisor/runner.py` | مسیر خودکار: اجرا با هارنس، مرحله، تلاش، بودجه |
| `supervisor/loop.py` | یک tick: چک ماشینی → مشاور → تصمیم → کامیت |
| `supervisor/evidence.py` | چک‌های قابل اندازه‌گیری + شاهد + کامیت گیت |
| `supervisor/ollama.py` | داور محلی با خروجی JSON اجباری |
| `supervisor/preflight.py` | fail-fast وجود مدل داور + نوشتن NEXT-ACTION |
| `supervisor/telemetry.py` | جمع‌آوری `/api/live`: Ollama (probe غیرمسدودکننده) + system + DSH + activity |
| `supervisor/executor.py` | آداپتور `script` و `dsh` |
| `supervisor/guard.py` | ری‌استارت خودکار اولاما (قابل pause/resume) |
| `supervisor/watch.py` | ناظر خودکار پروژه‌ها (tick امن پس از settle) |
| `supervisor/health.py` | تست سرتاسری DSH → ناظر → Ollama |
| `supervisor/boot.py` + `web.cmd` | راه‌اندازی یک‌کلیک (Ollama + guard + watch + panel) |
| `supervisor/sync.py` + `importer.py` | همگام‌سازی سشن‌ها |

## ۴. دروازهٔ کیفیت و نقش اولاما

**دروازهٔ اصلی چک ماشینی است** (قطعیت از کد می‌آید، نه از مدل):

- `file_exists` — فایل ساخته شد؟
- `file_contains` — الگو در فایل هست؟
- `command` — دستور با کد خروج انتظاری تمام شد؟ (مثلاً تست‌ها)
- `git_scope` — تغییرات فقط داخل فایل‌های مجاز بود؟

**اولاما نقش «مشاور» دارد، نه دروازه** (`judge.mode: "advisor"` پیش‌فرض):

- چک ماشینی سبز → مرحله قبول و commit می‌شود، حتی اگر داور مخالف باشد؛
  نظر داور فقط به‌عنوان «توصیهٔ غیرمسدودکننده» ثبت می‌شود.
- اولاما در دسترس نباشد → preflight متوقف می‌کند، مرحله `unreviewed` می‌ماند و **هیچ تلاشی مصرف نمی‌شود** (پیش‌فرض امن).
- برای رفتار قدیمی (فقط چک ماشینی) `judge.require_model=false` را در `config.json` پروژه بگذار؛ این یک opt-out صریح است.
- حالت سخت‌گیرانهٔ قدیمی با `"judge": {"mode": "gate"}` در دسترس است.

**چرا؟** در تست‌های واقعی، داورِ ۸ میلیاردی بارها شمردن را اشتباه می‌کرد، فایل
موجود را «نیست» می‌گفت و با خودش تناقض داشت. دقت از چک‌ها می‌آمد، نه از داور.

**مرز معماری (مهم):** DSH هیچ اتصال مستقیمی به Ollama ندارد و Ollama را
به‌عنوان provider نمی‌شناسد. DSH فقط با `api.deepseek.com` حرف می‌زند. تنها پل،
همین سوپروایزر است: `watch`/`loop`/`run` کار DSH را می‌گیرد، چک ماشینی را اجرا
می‌کند و بعد Ollama را به‌عنوان داور HTTP صدا می‌زند. پنل `/live` هم «دفتر
فعالیت داور» است، نه observer ترافیک DSH؛ اگر هیچ tickی اجرا نشود، صاف‌بودن
نمودارها یعنی «هیچ داوری‌ای درخواست نشده»، نه خرابی نمودار.

## ۵. ساخت پروژهٔ جدید

```powershell
python -m supervisor init --project my-app --mode dsh
```

سپس `projects/my-app/goal.md` را پر کن و `python -m supervisor plan --project my-app`
تا پلن ساخته شود. هر مرحله باید **دست‌کم یک چک ماشینی** داشته باشد؛ پلن بدون چک
اعتبارسنجی نمی‌شود.

## ۶. امنیت، هم‌زمانی و بودجه

- هر مرحلهٔ قبول‌شده یک `git commit` می‌شود؛ **اگر commit ناموفق باشد، مرحله موفق
  ثبت نمی‌شود** و حکم آن `fail` است (نه `pass`).
- چک‌های `command` به‌صورت **argv** و بدون shell اجرا می‌شوند؛ allowlist فقط یک
  لایهٔ کاهش ریسک است، **مرز امنیتی نیست** و جای sandbox/VM/container را نمی‌گیرد.
  اجرای واقعی با همان دسترسی کاربر است؛ برای جداسازی کامل از Docker یا VM استفاده کن.
- کلید `DEEPSEEK_API_KEY` فقط به پروسهٔ DSH داده می‌شود؛ محیط چک‌ها و تست‌ها آن را
  نمی‌بیند.
- `limits.max_attempts_per_step` سقف **تلاش تولید** است؛ قطع داور تلاش را مصرف
  نمی‌کند و شواهد برای بازبینی مجدد نگه داشته می‌شود. `max_total_minutes` سقف زمان است.
- `boot` فقط PIDهایی را متوقف می‌کند که در `logs/processes.json` با PID + زمان شروع
  ثبت شده‌اند؛ میزبان DSH کاربر یا پروسهٔ مستقل دیگر هرگز بسته نمی‌شود.
- فقط `127.0.0.1` گوش داده می‌شود.

## ۷. تست‌ها

```powershell
run-tests.cmd                                   # یا:
python -m unittest discover -s tests -v
```

۶۲ تست قدیمی + تست‌های فاز ۱ (قفل بین‌پردازه‌ای، مالکیت پردازش، استخراج شواهد
تلاش، بازیابی session، fingerprint محتوایی، پلن اتمیک و ایزولاسیون DB) + تست‌های
فاز ۲ (incremental/cumulative، dedupe، session ناقص، migration/rebuld،
`/api/projects` و اتصال Session به پروژه) + تست‌های فاز ۳ (صف/اولویت/وابستگی/
هم‌زمانی/retry/restart) + فاز ۴ (هدف/تأیید/پلن) + فاز ۵ (پیام/صف/SDK)
+ فاز ۶ (Issue/Revision/Review) + فاز ۷ (TestOrchestrator) + فاز ۸ (Security/Release) + فاز ۹ (Multi-agent)؛ در مجموع **۱۸۳ تست**.

تست‌ها همه در پوشهٔ موقت اجرا می‌شوند و هیچ دادهٔ پروژه‌ای را لمس نمی‌کنند:
اعتبارسنجی پلنِ بدون چک، مسدودکردن فرمان‌های خطرناک، نقش مشاور (داور منفی و
داور قطع)، شکستِ commit، probe غیرمسدودکنندهٔ تلمتری، محاسبهٔ نرخ خطا،
منطق settle/tick ناظر خودکار، قفل/lease، usage و اتصال پروژه/Session.

علاوه بر تست واحد، **تست سرتاسری واقعی** (DSH + Ollama) را جدا اجرا کن:

```powershell
python -m supervisor health --model qwen3:4b
```

خروجی ۰ یعنی کل زنجیره سالم است؛ خروجی ۱ نام مورد شکست‌خورده را نشان می‌دهد.

## ۸. خروجی‌ها

- `projects/<name>/workspace/` — کد/فایل تولیدشده (با گیت داخلی)
- `projects/<name>/state/NEXT-ACTION.md` — دستور مرحلهٔ بعد
- `projects/<name>/state/state.json` — وضعیت گام‌به‌گام
- `projects/<name>/CHANGELOG.md` — تاریخچهٔ هر تلاش

## ۹. نمونه‌های واقعی

- `projects/demo` — اجرای script-mode (بدون هزینهٔ توکن)
- `projects/textstats` — اجرای واقعی با هارنس (۳ مرحله، ۹ تست، ۲۹۶٬۵۸۰ توکن session)
- `projects/expenses` — پروژهٔ کامل ۹ مرحله‌ای با CLI
- `projects/market-x8` — تحقیق بازار + خروجی اکسل چندشیتی + گزارش نظارت
- `projects/healthcheck` — تست واقعی DSH → چک ماشینی → داور Ollama (یک مرحله، `qwen3:4b`)

گزارش کامل اصلاح، شواهد تست و مسیر شکست/بازیابی:
[`docs/FIX-2026-12-08-connection.md`](docs/FIX-2026-12-08-connection.md).

گزارش فاز صفر تا نه:
[`docs/PHASE0-AUDIT-2026-12-09.md`](docs/PHASE0-AUDIT-2026-12-09.md) ·
[`docs/PHASE1-RESULT-2026-12-09.md`](docs/PHASE1-RESULT-2026-12-09.md) ·
[`docs/PHASE2-RESULT-2026-12-09.md`](docs/PHASE2-RESULT-2026-12-09.md) ·
[`docs/PHASE3-RESULT-2026-12-09.md`](docs/PHASE3-RESULT-2026-12-09.md) ·
[`docs/PHASE4-RESULT-2026-12-09.md`](docs/PHASE4-RESULT-2026-12-09.md) ·
[`docs/PHASE5-RESULT-2026-12-09.md`](docs/PHASE5-RESULT-2026-12-09.md) ·
[`docs/PHASE6-RESULT-2026-12-09.md`](docs/PHASE6-RESULT-2026-12-09.md) ·
[`docs/PHASE7-RESULT-2026-12-09.md`](docs/PHASE7-RESULT-2026-12-09.md) ·
[`docs/PHASE8-RESULT-2026-12-09.md`](docs/PHASE8-RESULT-2026-12-09.md) ·
[`docs/PHASE9-RESULT-2026-12-09.md`](docs/PHASE9-RESULT-2026-12-09.md).

## 10. Windows single-user check opt-in

The check sandbox is fail-closed by default: only one process may run. A trusted
local project whose CLI tests spawn child processes can opt in explicitly in
its `config.json`:

```json
{
  "quality": {
    "require_command_check": true,
    "allow_check_children": false
  }
}
```

Change `allow_check_children` to `true` only for that trusted local project.
The opt-in permits a bounded budget of 64 processes; timeout and kill-on-close
still apply. It is per-project and is not enabled globally.

If a default check fails with `WinError 1816`, the evidence detail now includes
an explicit hint to set this option for a trusted CLI project. The check still
fails until the opt-in is applied; it never silently weakens the sandbox.

Samples:

- default-safe: `docs/config.example.json`
- explicit opt-in: `docs/config.check-children.example.json`

Current local inventory: 27 projects; only `usage-eval` has
`allow_check_children=true`. `local-eval` and all other projects remain
default-false. `usage-eval` default check fails with the hint; its opt-in check
passes 10 tests. `local-eval` passes 4 tests with no opt-in.

Risk: child processes can do more than the default single-process check. Do not
enable it for untrusted projects, multi-user deployment, or code you have not
reviewed. Windows Clean Install and remote CI remain separate release gates.
