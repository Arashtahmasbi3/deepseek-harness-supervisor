# گزارش فاز صفر — دیباگ، نقشهٔ معماری و وضعیت واقعی

**تاریخ:** ۲۰۲۶-۱۲-۰۹ (Asia/Tehran)  
**دامنه:** کل مخزن `ollama otumasion` تا لحظهٔ این گزارش  
**نوع کار:** فقط تشخیص و بازتولید؛ **هیچ تغییری در کد production اعمال نشد.**  
**خروجی همراه:** پروب‌های بازتولید در `_e2e/phase0_probe.py` و `_e2e/phase0_inspect.py` (محلی/ignored، نه production).

> **تصحیح مهم فاز ۲ (۲۰۲۶-۱۲-۰۹):** بازبینی قرارداد DSH v4 نشان داد `assistant/message.data.usage` **incremental برای هر step** است، نه cumulative. بنابراین جمع `zstd_usage.js` درست بود؛ باگ اصلی `extract_usage` بود که `max` می‌گرفت و فقط usage آخرین step را در `state.stats` می‌نوشت. اعداد زیر در بخش ۵ (۱۰٬۶۲۹ در برابر ۷۷٬۱۲۶ و …) **کم‌شماری state** را نشان می‌دهند، نه بیش‌شماری داشبورد. جزئیات و اصلاح: [`PHASE2-RESULT-2026-12-09.md`](PHASE2-RESULT-2026-12-09.md).

---

## ۰. خلاصهٔ مدیریتی

### چه چیزی واقعاً کار می‌کند

- زنجیرهٔ **DSH → چک ماشینی → Ollama → commit** در یک اجرای واقعی سالم است: `python -m supervisor health --model qwen3:4b` هر ۹ بررسی را `OK` داد (اجرای DSH: ۷٫۲۰s، داوری: ۸٫۶۶s، پنل: ۰٫۲۳s).
- ۶۲ تست واحد/HTTP/مدل، همه سبز: `Ran 62 tests in 7.7s — OK`.
- ۹ پروژهٔ نمونه در وضعیت `done` هستند و پلن همهٔ آن‌ها با `validate` معتبر است.
- commit گیت، ledger، `state.json`، `CHANGELOG.md`، `CHECKLIST.md` و `NEXT-ACTION.md` ساخته می‌شوند.
- `watch` بعد از settle و فقط یک‌بار برای هر fingerprint داوری می‌کند؛ preflight از skip بی‌صدا جلوگیری می‌کند.
- داشبورد `/live` روی دادهٔ واقعی Ollama/سرور/سیستم/SQLite کار می‌کند و SSE + polling دارد.

### چه چیزی کار نمی‌کند (ریسک‌های اصلی)

| # | یافته | اثر |
|---|---|---|
| ۱ | **هیچ قفل per-project یا scheduler وجود ندارد**؛ `watch` مرحلهٔ `running` را هم «باز» می‌بیند و می‌تواند هم‌زمان با `run` همان پروژه را tick کند. | خرابی state/commit، دوبار داوری، از دست رفتن به‌روزرسانی‌ها. |
| ۲ | **`boot` همهٔ `DeepSeek Harness.exe`/`dsh.exe` را می‌کشد**، نه فقط پروسهٔ قبلی خودش. | می‌تواند میزبان/سشن فعال کاربر یا حتی خودِ اجرای DSH ناظر را بکشد. |
| ۳ | **`state.stats` توکن DSH را کم‌می‌شمارد**؛ `executor.extract_usage` از `max` استفاده می‌کند و فقط آخرین step را می‌بیند (`zstd_usage.js` درست جمع می‌زند). | گزارش پروژه/کامیت/بودجه ۱۰–۳۰ برابر کمتر از واقعیت؛ داشبورد zstd در این مورد درست بود. |
| ۴ | **داشبورد هیچ اتصالی به state پروژه‌ها ندارد** و session را از «جدیدترین فایل `.dsh`» می‌خواند. | داشبورد وضعیت واقعی اجرای Supervisor را نشان نمی‌دهد؛ session اشتباه/بی‌ربط. |
| ۵ | **مسیر خودکار `run` در `boot` اجرا نمی‌شود**؛ `boot` فقط `watch` را بالا می‌آورد که کار اجرا نمی‌کند. | سیستم «Autonomous Supervisor» نیست؛ ناظر نیمه‌خودکار است. |
| ۶ | **session کهنهٔ DSH قابل بازیابی نیست**؛ خطای `unknown session` به‌صورت تلاش شکست‌خورده ثبت می‌شود. | یک بار خرابی session، پروژه را تا ویرایش دستی `state.json` قفل می‌کند. |

### حکم فاز صفر

پایهٔ اجرایی (executor/check/judge/commit) **قابل اتکاست**؛ اما لایهٔ **کنترل، هم‌زمانی، وضعیت پروژه و داشبورد** هنوز در سطح یک «ناظر نیمه‌خودکار» است، نه «Supervisor خودمختار». قبل از افزودن Agent/داشبورد جدید، باید P0های زیر حل شوند.

### ۰٫۱. انطباق با چک‌لیست فاز صفر

| بند چک‌لیست | وضعیت | محل گزارش |
|---|---|---|
| نقشهٔ کامل معماری و ارتباط ماژول‌ها | ✅ | §۱ |
| نقطهٔ ورود و تمام مسیرهای اجرایی | ✅ | §۱٫۲ |
| بررسی `runner.py`/`executor.py`/`loop.py`/`watch.py` | ✅ | §۲ |
| ساختار `goal.md`/`plan.json` و ایجاد/خواندن/به‌روزرسانی | ✅ | §۳ |
| استخراج توابع اجرای DSH | ✅ | §۴٫۱ |
| Session ID: تولید/ذخیره/بازیابی | ✅ | §۴٫۲ |
| انتقال پیام/نتیجه Supervisor ↔ DSH | ✅ | §۴٫۳ |
| حالت‌های شکست و Exceptionها | ✅ | §۶ |
| SQLite و تطابق state واقعی با Dashboard | ✅ | §۵ |
| اجرای تست‌های موجود و ثبت نتیجه | ✅ | §۷٫۱ |
| ناسازگاری تعداد تست‌ها | ✅ | §۷٫۳ |
| کد تکراری/مسیر بلااستفاده/قابلیت نیمه‌کاره | ✅ | §۹ |

---

## ۱. نقشهٔ معماری

### ۱٫۱. ماژول‌ها و مسئولیت‌ها

| ماژول | مسئولیت اصلی |
|---|---|
| `supervisor/__main__.py` | CLI، همهٔ subcommandها، ورودی برنامه |
| `supervisor/settings.py` | `ROOT`، کشف پروژه، merge پیش‌فرض‌ها، `.env` |
| `supervisor/plan.py` | خواندن/اعتبارسنجی `plan.json`، dataclass `Step` |
| `supervisor/planner.py` | شکستن goal با DeepSeek API + نقد Ollama + دروازهٔ ۸ جنبه |
| `supervisor/llm.py` | کلاینت مستقیم `api.deepseek.com` (فقط برای planning/revision) |
| `supervisor/runner.py` | مسیر خودکار: اجرا، تلاش، بودجه، follow-up، report |
| `supervisor/executor.py` | آداپتور `script` و `dsh`؛ تنها جایی که DSH واقعاً اجرا می‌شود |
| `supervisor/loop.py` | یک tick نیمه‌خودکار: چک ماشینی → داور → commit → NEXT-ACTION |
| `supervisor/watch.py` | ناظر پس‌زمینه: fingerprint + settle + tick امن |
| `supervisor/evidence.py` | چک‌های ماشینی، git، digest، command policy |
| `supervisor/gate.py` | تصمیم مشترک runner/loop: advisor در برابر gate |
| `supervisor/ollama.py` | داور محلی، JSON اجباری، activity event |
| `supervisor/preflight.py` | fail-fast داور/مدل + NEXT-ACTION |
| `supervisor/state.py` | `state.json` + `ledger.jsonl`، reconcile، counts |
| `supervisor/docs.py` | master prompt، changelog، checklist، parse `CHECKLIST:` |
| `supervisor/sandbox.py` | Job Object ویندوز / proxy مرده / Docker اختیاری برای command check |
| `supervisor/guard.py` | زنده نگه‌داشتن Ollama با backoff و pause/resume |
| `supervisor/boot.py` | راه‌اندازی یک‌کلیک: kill hosts + guard + sync + watch + proxy + panel + web |
| `supervisor/weblaunch.py` | اجرای `dsh --profile web`، استخراج URL توکن‌دار، clipboard |
| `supervisor/sync.py` + `importer.py` | خواندن session دسکتاپ (zstd) و ساخت `messages.jsonl`/`history.md` |
| `supervisor/telemetry.py` | snapshot `/api/live`: Ollama، system، DSH usage، activity، history |
| `supervisor/history.py` | SQLite تاریخچهٔ ۷ روزه، retention و downsample |
| `supervisor/serverlog.py` | tail افزایشی `server.log` اولاما |
| `supervisor/activity.py` | `ollama-activity.jsonl` + `ollama-status.json` |
| `supervisor/ollama_panel.py` + `live.html` | HTTP panel، `/live`، `/api/live`، SSE |
| `supervisor/proxy.py` | proxy توکن‌شمار ۱۱۴۳۵ |
| `supervisor/metrics.py` | CPU/RAM/GPU/پروسه‌ها |
| `supervisor/dsh_usage.py` + `zstd_usage.js` | خواندن usage از جدیدترین session DSH |
| `supervisor/health.py` | تست سرتاسری واقعی DSH → check → Ollama |

### ۱٫۲. نقطهٔ ورود و تمام مسیرهای اجرایی

**نقطهٔ ورود اصلی:** `python -m supervisor <command>` → `supervisor/__main__.py:main()`.

| مسیر | نقطهٔ شروع | خروجی |
|---|---|---|
| CLI | `__main__.py:683` | dispatch به `cmd_*` |
| یک‌کلیک ویندوز | `web.cmd` → `boot` | guard/sync/watch/proxy/panel + `dsh web` |
| پنل مستقل | `panel.cmd` → `panel --port 8771` | داشبورد و API |
| تست واحد | `run-tests.cmd` → `unittest discover` | ۶۲ تست |
| تست جامع دستی | `final_check.py` | تست‌های واحد + validate + داور + پنل + loop واقعی |
| اجرای پروژه | `run --project X` | `runner.Supervisor.run()` |
| tick نیمه‌خودکار | `loop --project X` | `loop.tick()` |
| ناظر خودکار | `watch` / `boot` | `watch.watch()` |
| سلامت | `health` | `health.run()` |
| همگام‌سازی | `sync` / `sync-all` | `importer`/`sync` |
| اسکریپت‌های پروژه | `plan.json → command check` | `sandbox.run()` |
| ابزار UI | `tools/*.js`, `mbt/driver.py` | CDP/Playwright خارج از حلقه |

### ۱٫۳. توپولوژی زمان اجرا (وضعیت واقعی این ماشین)

```text
web.cmd / boot
 ├─ guard        python -m supervisor guard --interval 60 --model qwen3:4b
 ├─ sync-all     python -m supervisor sync-all --watch --interval 15
 ├─ watch        python -m supervisor watch --interval 15
 ├─ proxy        python -m supervisor proxy --port 11435   → 127.0.0.1:11434
 ├─ panel        python -m supervisor panel --port 8771
 └─ weblaunch    dsh --profile web --port 3080 --no-open   → URL توکن‌دار

Ollama      127.0.0.1:11434   (qwen3:4b, qwen3:8b)
DSH         C:\...\DeepSeek Harness\...\dsh.cmd   0.2.2-rc.5
DSH legacy  D:\SepehrAI\dsh-sdk-venv\Scripts\dsh.exe  0.2.2-rc.2
```

نکتهٔ مهم: پروژه‌های `textstats` و `followup-test` در config خود به **DSH قدیمی روی D:** و `DSH_HOME=D:\SepehrAI\dsh-home` اشاره می‌کنند؛ بقیهٔ پروژه‌ها از DSH فعلی روی C: استفاده می‌کنند. این دو runtime/home در ادامه باعث ناسازگاری session/usage می‌شوند.

### ۱٫۴. نقشهٔ جریان داده

```text
goal.md
  │ planner.draft (DeepSeek API) + critique (Ollama)
  ▼
plan.json ──────────────┐
  │                     │
  ▼                     ▼
Supervisor/loop      executor.run (script | dsh)
  │                     │  └─ dsh --profile headless --json [--session-id]
  │                     │       ├─ workspace files
  │                     │       ├─ stdout NDJSON → final text + sessionId + usage
  │                     │       └─ raw-<step>-<attempt>.jsonl
  ▼                     ▼
evidence.run_checks (file_exists/file_contains/command/git_scope)
  │
  ▼
evidence.build_digest → ollama.Judge /api/chat → verdict JSON
  │
  ▼
gate.decide → commit (git) → state.json + ledger.jsonl
  │
  ├─ CHANGELOG.md / CHECKLIST.md / NEXT-ACTION.md / report.md
  └─ follow-up: DSH planner → plan.json بزرگ‌تر → دور بعد

مسیر مستقل داشبورد:
Ollama /api/tags,/ps,/version ─┐
Ollama server.log (GIN) ───────┤
activity.jsonl + proxy.jsonl ──┼→ telemetry.snapshot → /api/live → live.html
metrics (CPU/RAM/GPU/psutil) ──┤                         └→ history.record → telemetry.sqlite
~/.dsh/sessions/** (zstd) ─────┘
```

**دو مسیر مستقل‌اند:** مسیر Supervisor (state پروژه) و مسیر Dashboard (telemetry). هیچ join یا project_id بین آن‌ها وجود ندارد. این ریشهٔ ناسازگاری «وضعیت واقعی اجرا با داشبورد» است.

### ۱٫۵. منابع حقیقت (Source of Truth)

| داده | فایل/DB | مصرف‌کننده | وضعیت |
|---|---|---|---|
| هدف | `projects/<p>/goal.md` | planner، prompt، digest | BOM در بعضی فایل‌ها |
| پلن | `projects/<p>/plan.json` | runner/loop/validate | append-only توسط follow-up |
| وضعیت مراحل | `projects/<p>/state/state.json` | runner/loop/status/report | truth پروژه |
| audit trail | `state/ledger.jsonl` | انسان/گزارش | append-only، ۲۰۰ مورد آخر در state |
| اسناد | `CHANGELOG.md`، `CHECKLIST.md`، `NEXT-ACTION.md` | انسان | بازتولیدشدنی |
| حافظهٔ DSH | `state.dsh_session` + `~/.dsh`/`D:\...\dsh-home` | runner | یک ID تصادفی |
| telemetry | `logs/telemetry.sqlite` | dashboard | فقط سری‌های عددی |
| رویداد داور | `logs/ollama-activity.jsonl` | dashboard | فقط ۱۲۰ رویداد آخر خوانده می‌شود |
| usage DSH | `~/.dsh/sessions/**` | dashboard | جدیدترین session، نه session پروژه |

---

## ۲. بررسی عمیق `runner.py`، `loop.py`، `watch.py`، `executor.py`

### ۲٫۱. `runner.py` — مسیر خودکار

`Supervisor.__init__` (`runner.py:36`) این کارها را می‌کند:

1. `Project.ensure_dirs()`.
2. `load_plan()` و `validate()`؛ پلن invalid → `SystemExit`.
3. ساخت `Store` (که همان لحظه `state.json` را می‌نویسد).
4. `Judge`، `exec_cfg`، `limits`، `git_cfg`.
5. `session_id = f"supervisor-{project.name}"` — **این فیلد هیچ‌جا استفاده نمی‌شود** (dead code).

`run()` (`runner.py:75`):

- `set_phase("running")`.
- اولین step غیر-`passed` را پیدا می‌کند.
- اگر judge فعال است: `preflight.check()`؛ در صورت خطا → `phase=blocked`، `NEXT-ACTION.md`، `report.md`، `return` (هیچ تلاشی مصرف نمی‌شود).
- اگر step قبلاً `unreviewed` بوده و داور برگشته: به `pending` بازگشایی می‌کند (ولی `attempts` را صفر نمی‌کند).
- `evidence.ensure_repo()`.
- `docs.ensure_docs()` و `write_checklist()`.
- `_loop()`.

`_loop()`:

```text
while True:
    if not _run_steps(): return
    if not _extend_with_followups(): break
_finish("done")
```

`_run_steps()` (`runner.py:134`):

- steps را به ترتیب طی می‌کند؛ `unreviewed` → `blocked` و توقف.
- بودجه (`max_total_minutes`, `max_executor_calls`, `max_judge_calls`) را چک می‌کند.
- تا `max_attempts_per_step` تلاش می‌کند؛ هر تلاش `_attempt()`.
- اگر بعد از تلاش‌ها pass نشد: `blocked`، `blocked_events++`، `_finish("blocked")`.

`_attempt()` (`runner.py:186`):

1. `attempts++`، `status=running`، `save()`.
2. اگر mode=`dsh` و `session_mode=per_project`: `session = store.data["dsh_session"]`.
3. `executor.run(...)` → `ExecResult`.
4. اگر `session_id` در meta: ذخیره در `store.data["dsh_session"]`.
5. `executor_calls++`، سپس `setdefault` برای token keys.
6. ذخیرهٔ usage در step و stats؛ `raw-*.jsonl` از ۲۰٬۰۰۰ کاراکتر آخر.
7. `evidence.run_checks(...)`.
8. `machine_ok = all(...)` — **برای لیست خالی `True` است** (برخلاف `loop`).
9. ساخت digest (بدون inventory) → `Judge.verdict`.
10. `gate.decide()`.
11. Judge error و `require_model` → `status=unreviewed` و `_record_attempt(passed=False)`.
12. در صورت pass: `commit_step()`؛ شکست commit → `verdict=fail`، `status=failed`.
13. ذخیره و ثبت changelog.

**نکات مهم:**

- **`attempts` قبل از فراخوانی داور increment می‌شود.** اگر executor موفق باشد ولی داور وسط کار قطع شود، step با `unreviewed` و `attempts=1` ذخیره می‌شود. این با ادعای README که «تلاش مصرف نمی‌شود» برای preflight درست است، ولی برای قطعِ وسط اجرا نادرست است. پروب `[A]` این را تأیید کرد: `phase=blocked status=unreviewed attempts=1`.
- **digest در runner فاقد `inventory` است**، در حالی که `loop` آن را پاس می‌دهد (`loop.py:140`). این دقیقاً همان blind spotی است که قبلاً برای داور «فایل وجود ندارد» درست شده بود؛ در runner باقی مانده است.
- **`machine_ok = all([]) == True`** ریسک latent است؛ `validate` معمولاً مانع می‌شود، اما اگر plan از مسیر دیگری بیاید (مثلاً state/plan دستی یا follow-up با باگ) step بدون چک خودکار pass می‌شود.
- `state["stats"]["executor_calls"] += 1` **قبل از** `setdefault` است (`runner.py:214-224`)؛ state قدیمی بدون این کلید → `KeyError` و `phase=error`.
- `_record_attempt` برای `unreviewed` هم heading «رد شد» می‌نویسد؛ audit trail گمراه‌کننده است.
- `session_mode` فقط با مقدار دقیق `per_project` فعال می‌شود؛ هر مقدار دیگر (مثلاً `per_step`) بی‌صدا به «بدون session» تبدیل می‌شود.

### ۲٫۲. `loop.py` — tick نیمه‌خودکار

`tick()` (`loop.py:52`):

1. `load_plan` + `Store`.
2. `ensure_repo` (اگر git فعال).
3. اولین step غیر-`passed`؛ اگر `blocked` → برگشت فوری.
4. `preflight.check()`؛ اگر داور نبود → `unreviewed`، `NEXT-ACTION.md`، بدون increment `attempts`.
5. `evidence.run_checks`؛ `machine_ok = bool(checks) and all(...)`.
6. فقط اگر `machine_ok` باشد داور صدا زده می‌شود؛ digest شامل `inventory` است.
7. `gate.decide`.
8. `attempts++`، commit، state، `NEXT-ACTION.md`، checklist/changelog.

**تفاوت‌های مهم با runner:**

| موضوع | `run` | `loop` |
|---|---|---|
| اجرای کار | خودش DSH را اجرا می‌کند | فرض می‌کند کار قبلاً انجام شده |
| ورودی gate | exit code executor + checks | فقط checks |
| محل increment attempts | قبل از داور | بعد از داور |
| inventory در digest | ندارد | دارد |
| لیست خالی checks | `True` (خطر latent) | `False` |
| commit failure → verdict | `fail` | **`pass`** (با status failed) |
| follow-up | دارد | ندارد |

**باگ تأییدشده:** در `loop` اگر داور `pass` بدهد ولی commit شکست بخورد:

```text
summary.passed = False
status = failed
verdict = pass          ← تناقض
gaps = ["ثبت گیت (commit) ناموفق بود ..."]
```

این در پروب `[B]` بازتولید شد. `runner` در همین حالت `verdict=fail` می‌گذارد؛ پس دو مسیر audit یک واقعیت را دو جور ثبت می‌کنند.

### ۲٫۳. `watch.py` — ناظر خودکار

`observe_project()`:

- `_first_open_step()`: `state.json` را مستقیم می‌خواند (بدون نوشتن).
- اگر judge خاموش/`require_model` و مدل آماده نباشد → `judge_unavailable` و بدون tick.
- fingerprint از فایل‌های workspace (بدون `.git`, `node_modules`, …).
- اولین مشاهده → `changed_at` و برگشت؛ بعد از `settle` یک‌بار tick.
- `ticked_fingerprint == current` → دیگر tick نمی‌کند.

**مشکلات:**

1. **`_first_open_step` وضعیت `running` را «باز» برمی‌گرداند** (`watch.py:87-97`). پروب `[D]`:
   ```text
   returned = s1   status = running
   ```
   یعنی اگر `run` در حال اجرای یک step باشد، `watch` می‌تواند همان step را دوباره audit/tick کند؛ بدون قفل per-project این یک race واقعی است.

2. **`unreviewed` بعد از قطع داورِ وسط tick، دیگر retry نمی‌شود.** شرط `watch.py:143` فقط `judge_unavailable` را استثنا می‌کند، نه `unreviewed`. پروب `[E]`:
   ```text
   first=None  second_unreviewed=True  third=None  ticks=1
   ```
   یعنی تا وقتی فایل workspace تغییر نکند، step `unreviewed` گیر می‌کند.

3. `ticked_fingerprint` برای stepهای failed هم ثبت می‌شود؛ پس watch تا تغییر بعدی workspace دوباره تلاش نمی‌کند (این تا حدی عمدی است، اما در عمل «تلاش خودکار مجدد» وجود ندارد).

4. `_acquire_lock` فقط `psutil.pid_exists` را چک می‌کند؛ اگر PID به پروسهٔ بی‌ربطی reuse شود، watch برای همیشه «another watcher is running» می‌دهد (بدون بررسی command line).

### ۲٫۴. `executor.py` — تنها نقطهٔ اجرای DSH

- `resolve_dsh()`: اول `executor.dsh_command`، بعد `DSH_EXE`، بعد `PATH`، بعد fallback قدیمی `D:\SepehrAI\dsh-sdk-venv\Scripts\dsh.exe`.
- `task_text()`: instruction + acceptance + master prompt + دستور `CHECKLIST:`.
- `run()`:
  - `script`: `subprocess.run(command, shell=True, timeout=...)` — **بدون denylist و بدون sandbox**.
  - `dsh`: `exec_dsh()`.
- `exec_dsh()`:
  ```text
  dsh --profile headless --json [--session-id ID]
      [--permission-mode ...] [--approval-policy ...] <task>
  ```
  - cwd = workspace؛ env = ارثی + `PYTHONIOENCODING` + `DSH_HOME` + `DEEPSEEK_API_KEY` از `.env`.
  - timeout از config.
  - `stdout` NDJSON → `extract_final_message`, `extract_session_id`, `extract_usage`.
  - فقط `MISSING_CREDENTIAL` به `error` تبدیل می‌شود؛ سایر خطاها فقط exit code.
  - `raw` = ۲۰٬۰۰۰ کاراکتر آخر stdout+stderr.

**اعتبارسنجی CLI:** با `dsh --profile headless --help` (نسخهٔ 0.2.2-rc.5) تأیید شد که `--json`, `--session-id`, `--permission-mode`, `--approval-policy` همه معتبرند. بنابراین فراخوانی executor از نظر syntax درست است.

**مشکلات executor:**

- `script` executor از `sandbox.run` و `evidence.blocked_command` استفاده نمی‌کند؛ یک `command` مخرب در plan (در mode=`script`) بدون فیلتر اجرا می‌شود.
- `subprocess.run(timeout=...)` روی ویندوز فقط shell را می‌کشد؛ فرزندان ممکن است باقی بمانند (برخلاف `sandbox` که Job Object دارد).
- `exec_dsh` خطاهای NDJSON نوع `error` را پارس نمی‌کند؛ فقط exit code را می‌بیند. مثال واقعی:
  ```json
  {"type":"error","message":"session ... does not exist; omit --session-id ..."}
  ```
  exit=1، ولی `result.error` خالی می‌ماند و gap فقط «کد خروج 1» است.
- task به‌صورت یک argument ویندوزی پاس می‌شود؛ با promptهای بزرگ‌تر از سقف command line (~32K) break می‌کند (بدون چک طول).
- `raw` فقط ۲۰K آخر است؛ اگر خطا ابتدای turn باشد، در فایل ذخیره‌شده نیست.

### ۲٫۵. `gate.py` — تصمیم

- `deterministic_ok=False` → همیشه fail.
- advisor: داور منفی فقط note؛ داور قطع + `require_model=True` → fail.
- gate: pass فقط با verdict=pass، confidence ≥ min، و gaps خالی.
- در `runner`، `deterministic_ok = result.ok and machine_ok`; در `loop` فقط `machine_ok`.

این طراحی «کد، نه مدل» درست است؛ اما تفاوت `deterministic_ok` بین دو مسیر باید مستند/یکسان شود.

---

## ۳. `goal.md`، `plan.json`، `state.json` و چرخهٔ حیات

### ۳٫۱. `goal.md`

- محل: `projects/<p>/goal.md` (قابل تغییر با `config.goal_file`).
- خواندن: `Project.goal_text()` با `read_text(encoding="utf-8").strip()` (`settings.py:126`).
- **باگ کوچک:** BOM حذف نمی‌شود. `healthcheck` در `state.json`:
  ```json
  "goal": "﻿# سلامت اتصال DeepSeek و Ollama..."
  ```
  BOM وارد prompt/Digest می‌شود. `plan.json` و `config.json` از `utf-8-sig` می‌خوانند، اما goal نه؛ ناسازگاری.
- ساخت: `init` یک فایل نمونه می‌سازد؛ کاربر باید دستی پر کند.

### ۳٫۲. `plan.json`

ساختار پایه:

```json
{
  "steps": [
    {
      "id": "s1",
      "title": "...",
      "instruction": "...",
      "acceptance": ["..."],
      "checks": [
        {"type": "file_exists", "path": "x.py"},
        {"type": "file_contains", "path": "x.py", "pattern": "def foo"},
        {"type": "command", "run": "{PY} -m unittest -q", "expect_exit": 0},
        {"type": "git_scope", "allow": ["*.py"]}
      ],
      "command": ""            // فقط script executor
    }
  ]
}
```

پلن تولیدشده توسط planner علاوه بر `steps` این‌ها را دارد: `goal`, `generated_at`, `unreviewed`, `phases`, `waived`. `load_plan` فقط `steps` را می‌خواند؛ `phases` برای coverage است و بعد از follow-up به‌روزرسانی نمی‌شود.

**چرخه:**

- `init` → اسکلت یک‌مرحله‌ای.
- `plan` → `planner.build()`: draft با DeepSeek → critique با Ollama → revise تا `rounds` → `write_plan()` (بکاپ در `plan.prev.json`).
- `validate` → `plan.validate()`: duplicate id، title/instruction/acceptance خالی، checks، نوع check، command/path/allow، و برای script وجود `command`.
- `run` → `load_plan` + `validate`؛ invalid → `SystemExit`.
- follow-up → `_append_steps()` انتهای `steps` را append می‌کند و `phases` را دست نمی‌زند.

**مشکل:** `cmd_plan` حتی وقتی coverage ناقص است یا `steps_without_checks` دارد، `plan.json` را **می‌نویسد** و بعد `return 2` می‌دهد. `run` بعداً همان پلن را رد می‌کند. یعنی `plan` می‌تواند یک artifact نامعتبر باقی بگذارد؛ rollback/atomic validation ندارد.

### ۳٫۳. `state.json` و `ledger.jsonl`

`state.json` شامل:

```text
project, goal, phase, message, created_at, updated_at, started_at,
finished_at, current, steps{id: {...}}, stats{...}, ledger[200],
dsh_session, last_judge, checklist_discovered, followup_rounds
```

هر step: `id/title/instruction/acceptance/status/attempts/verdict/confidence/reason/gaps/checks/started_at/finished_at/commit/duration_s/executor_exit/tokens_*/advisor/aspects`.

`Store`:

- `__init__`: load → اگر corrupt بود به `.corrupt` منتقل می‌کند → `_reconcile(plan)` → `save()`.
- `save()`: JSON با `indent=2`، temp + `os.replace` (atomic در همان process).
- `log()`: entry به `data["ledger"]` (حداکثر ۲۰۰) + append به `ledger.jsonl`.
- `counts()`: total/passed/failed/blocked/pending/running/unreviewed.
- `snapshot()`: deep copy + counts + ۴۰ ledger آخر.

**مشکل reconcile:** stepهایی که از plan حذف شده‌اند، حذف نمی‌شوند؛ به `blocked` تبدیل می‌شوند (`state.py:138-144`). پروب `[C]`:

```text
plan = []  →  steps = ['s1']  counts.total=1 blocked=1
```

نتیجه: `counts.total` با تعداد steps پلن یکی نیست؛ `report.md`/`CHECKLIST.md` ممکن است یک step شبح‌وار را نشان دهند؛ `retry` می‌تواند آن را pending کند ولی هرگز اجرا نشود؛ `done` شدن پلن با یک blocked orphan ممکن است.

**مشکل persist:** `Store.log()` بعد از `save()` در بعضی مسیرها (`loop.py:288`) دیگر save نمی‌شود؛ آن entry فقط در `ledger.jsonl` هست، نه در `ledger` داخل `state.json`. دو منبع audit کمی واگرا می‌شوند.

### ۳٫۴. وضعیت واقعی پروژه‌ها (در زمان گزارش)

| پروژه | phase | steps | session | executor_calls | total_tokens |
|---|---|---|---:|---|---:|
| browser-test | done | 9/9 passed | — | 0 | 0 |
| demo | done | 3/3 passed | — | 5 | 0 |
| expenses | done | 9/9 passed | — | 0 | 0 |
| followup-test | done | 3/3 passed | `session-15116b5b…` (D:) | 5 | 71,641 |
| healthcheck | done | 1/1 passed | `session-9ec30f9b…` (C:) | 1 | 10,629 |
| live-demo | done | 3/3 passed | — | 0 | 0 |
| loop-test | done | 1/1 passed | — | 0 | 0 |
| market-x8 | done | 4/4 passed | — | 0 | 0 |
| textstats | done | 3/3 passed | `session-427646d2…` (D:) | 3 | 65,142 |

**تفسیر:** پروژه‌هایی که با `loop` (عامل بیرونی) تمام شده‌اند `executor_calls=0` دارند؛ این طبیعی است، اما هیچ‌جا در UI/گزارش توضیح داده نشده که این عدد با تعداد تست‌ها یا با «تعداد کارهای انجام‌شده» یکی نیست. همچنین **هیچ پروژهٔ فعالی وجود ندارد**؛ `watch` عملاً بیکار است.

---

## ۴. DSH: اجرا، Session، انتقال پیام

### ۴٫۱. تمام توابعی که DSH را اجرا می‌کنند

| تابع | مسیر | کار |
|---|---|---|
| `executor.exec_dsh()` | `executor.py:156` | تنها subprocess واقعی `dsh --profile headless` |
| `executor.run()` | `executor.py:115` | dispatch به `exec_dsh` (mode=dsh) |
| `executor.run_prompt()` | `executor.py:225` | فراخوانی آزاد برای follow-up planner |
| `health.run()` | `health.py:198` | `exec_dsh` برای تست سلامت |
| `weblaunch.launch()` | `weblaunch.py:41` | `dsh --profile web` (نه headless) |
| `importer.decompress()` | `importer.py:73` | `DeepSeek Harness.exe` با `ELECTRON_RUN_AS_NODE=1` فقط برای decode لاگ (اجرای agent نیست) |

`planner.llm.chat()` مستقیماً به `api.deepseek.com` می‌رود و DSH را اجرا نمی‌کند.

### ۴٫۲. Session ID: تولید، ذخیره، بازیابی

1. اولین اجرای `exec_dsh` بدون `--session-id` → DSH یک session تصادفی می‌سازد و در NDJSON یک event می‌دهد:
   ```json
   {"type":"session","sessionId":"session-9ec30f9b-ba60-4c67-b734-8ed905f7e94b", ...}
   ```
2. `extract_session_id()` اولین چنین event را برمی‌گرداند (`executor.py:256`).
3. `runner._attempt()` آن را در `store.data["dsh_session"]` ذخیره می‌کند (`runner.py:212-213`).
4. در attempt بعدی، اگر `session_mode=="per_project"`، همان ID به `--session-id` داده می‌شود.
5. بازیابی فقط از `state.json` است؛ اگر state پاک شود، session فراموش می‌شود (فایل session در `.dsh` می‌ماند).
6. `Supervisor.session_id = f"supervisor-{name}"` ساخته می‌شود ولی **هیچ‌جا استفاده نمی‌شود**؛ نه ذخیره، نه پاس داده می‌شود.

**خطای session کهنه:** با `dsh --session-id session-does-not-exist ...`:

```text
{"type":"error","message":"session ... does not exist; omit --session-id to start a new Session"}
exit=1
```

`exec_dsh` این را به `error` تبدیل نمی‌کند؛ نتیجه: verdict fail با gap «کد خروج 1»، attempts مصرف می‌شود، و **هیچ منطقی برای پاک کردن ID کهنه و ساخت session جدید وجود ندارد**. یک بار حذف/جابه‌جایی session (یا تغییر `DSH_HOME`) پروژه را قفل می‌کند. این پروب مستقیم روی DSH انجام شد.

### ۴٫۳. انتقال پیام و نتیجه (Supervisor ↔ DSH)

```text
Supervisor ──(یک argument ویندوزی: task_text)──▶ dsh headless
                                                    │
                                                    ├─ tool calls/files در workspace
                                                    └─ stdout NDJSON
                                                         ├─ type=session  → sessionId
                                                         ├─ type=status   → usage (cumulative per turn)
                                                         ├─ type=final    → متن نهایی
                                                         └─ type=error    → نادیده گرفته می‌شود
Supervisor ◀── final text (extract_final_message) ───┘
           ◀── usage (max total across status events)
           ◀── raw 20K (فایل)
```

- **رفت‌وبرگشت واقعی وجود ندارد:** هر turn یک process جدید است؛ تنها تداوم، `--session-id` است.
- **تنها کانال ساختاریافته از DSH به Supervisor** بخش `CHECKLIST:` در متن نهایی است که `docs.parse_discovered()` می‌خواند (برای follow-up). اگر مدل آن را ننویسد، هیچ follow-upای کشف نمی‌شود.
- **tool callها/خطاهای میانی به Supervisor نمی‌رسند؛** فقط فایل‌ها و متن نهایی. برای یک «Supervisor مهندسی نرم‌افزار» این observability کافی نیست (نمی‌دانیم DSH چه دستورهایی زد، کجا شکست خورد، آیا تست را واقعاً اجرا کرد).
- `usage` در NDJSON **به‌ازای هر step** است (مثلاً `totalTokens` ۶٬۵۷۱ برای step 1 و ۶٬۶۸۷ برای step 2؛ جمع آن‌ها ۷۷٬۱۲۶ برای session). `extract_usage` قدیمی `max` می‌گرفت و فقط step آخر را ثبت می‌کرد؛ در فاز ۲ به جمع per-step اصلاح شد. `zstd_usage.js` این جمع را درست انجام می‌داد — بخش ۵ و تصحیح بالای گزارش.

### ۴٫۴. دو runtime و دو home

| پروژه | dsh_command | DSH_HOME | نسخه |
|---|---|---|---|
| textstats, followup-test | `D:\SepehrAI\dsh-sdk-venv\Scripts\dsh.exe` | `D:\SepehrAI\dsh-home` | 0.2.2-rc.2 |
| بقیه | `dsh` از PATH | پیش‌فرض `C:\Users\Arash\.dsh` | 0.2.2-rc.5 |

- `dsh_usage.SESSIONS = Path.home()/".dsh"/"sessions"` (`dsh_usage.py:16`) **`DSH_HOME` را نمی‌شناسد**؛ پس usage پروژه‌های D: را هرگز نمی‌بیند.
- `importer.find_session()` `DSH_HOME` env را می‌شناسد، اما `sync-all` مقدار `executor.dsh_home` پروژه را به آن نمی‌دهد؛ برای پروژه‌های D: شکست می‌خورد.
- نتیجه: **یک نصب قدیمی DSH با home جداگانه** در پروژه‌ها باقی مانده و با داشبورد/سینک فعلی سازگار نیست.

### ۴٫۵. تست سلامت واقعی (اجرای این فاز)

```text
[OK] ollama_ready      0.19s
[OK] judge_model       0.06s
[OK] preflight_gate    0.08s
[OK] dead_judge_rejected 2.05s
[OK] dsh_executor      7.20s  exit=0 file=True content=True
[OK] machine_checks    0.02s
[OK] ollama_verdict    8.66s  pass confidence=0.99
[OK] activity_ledger   0.02s
[OK] panel_live        0.23s
نتیجه: سالم
```

این یعنی مسیر واقعی DSH → check → Ollama → activity → panel در این ماشین **سالم** است. هر مشکل این گزارش در لایهٔ کنترل/داشبورد/هم‌زمانی است، نه در اتصال پایه.

---

## ۵. SQLite و داشبورد در برابر وضعیت واقعی

### ۵٫۱. مسیر دادهٔ داشبورد

```text
Telemetry.snapshot()
 ├─ OllamaProbe (tags/ps/version)         [پس‌زمینه، ۱Hz]
 ├─ serverlog.poll()                      [tail server.log]
 ├─ metrics.system() + process_usage_many [CPU/RAM/GPU]
 ├─ activity.recent(120)                  [verdict/lifecycle]
 ├─ proxy.recent(120)                     [توکن کلاینت‌های ۱۱۴۳۵]
 ├─ dsh_usage.read_usage()                [جدیدترین session در ~/.dsh]
 └─ history.record(snapshot)              [SQLite]
```

`/api/live` همان snapshot است؛ `?seconds>120` سری را از `Telemetry.history()` (حافظه یا SQLite) جایگزین می‌کند.

### ۵٫۲. طرح SQLite

`logs/telemetry.sqlite`:

```sql
CREATE TABLE samples (
  ts REAL PRIMARY KEY,
  ollama_up INTEGER, model_count INTEGER, ollama_cpu REAL,
  ollama_eval INTEGER, ds_out INTEGER,
  system_cpu REAL, system_ram REAL, system_gpu REAL, vram REAL
);
```

- یک ردیف در ثانیه، WAL، retention ۷ روز، prune هر ۵۰۰ ردیف.
- در زمان گزارش: **≈۷۰٬۲۰۰ ردیف** (۷۰٬۱۹۸ در نمونهٔ اولیه و ۷۰٬۵۶۵ چند دقیقه بعد؛ در حال رشد)، بازهٔ ۲۳٫۵ ساعت.
- ستون‌های `ollama_up`/`model_count` ذخیره می‌شوند ولی `series()` آن‌ها را برنمی‌گرداند؛ نمودار ۲۴ساعته قطعی سرویس را نشان نمی‌دهد.

### ۵٫۳. تناقض‌های عددی (شواهد)

| منبع | مقدار |
|---|---|
| `healthcheck/state.json` → `stats.total_tokens` | **۱۰٬۶۲۹** |
| `zstd_usage.js` روی session همان پروژه | **۷۷٬۱۲۶** (input 3,992 / output 1,710 / cache 71,424) |
| `textstats/state.json` → `total_tokens` | **۶۵٬۱۴۲** |
| `zstd_usage.js` روی session همان پروژه | **۲۹۶٬۵۸۰** (cache 276,352) |
| یک session چت ۶۳ پیامی: جمع `zstd_usage.js` | **۹٬۷۱۶٬۹۴۷** |
| همان session: آخرین `usage` واقعی (cumulative) | **۲۴۳٬۲۷۴** |
| مستندات `FINAL-REPORT` → ردیف‌های SQLite | **۶٬۴۲۹** |
| SQLite واقعی | **۷۰٬۱۹۸** |
| مستندات `FINAL-REPORT` → تعداد تست | **۴۹** |
| تست واقعی | **۶۲** |

### ۵٫۴. باگ اصلی: `extract_usage` مقدار `max` می‌گرفت (نه جمع stepها)

> **تصحیح فاز ۲:** این بخش در گزارش فاز صفر برعکس تشخیص داده شده بود. `zstd_usage.js` درست جمع می‌زند؛ `extract_usage` در `executor.py` با `max` فقط usage آخرین step را برمی‌گرداند. در فاز ۲ به `usage.aggregate_events` با کلید `(turn, step)` و حالت‌های incremental/cumulative تغییر کرد. اعداد زیر اکنون به‌عنوان شاهد **کم‌شماری state** معتبرند.

کد قدیمی (`executor.py`, `extract_usage`) مقدار **max** می‌گرفت:

```python
total["input"] = max(total["input"], int(usage.get("inputTokens") or 0))
total["output"] = max(total["output"], int(usage.get("outputTokens") or 0))
total["cache_read"] = max(total["cache_read"], int(usage.get("cacheReadTokens") or 0))
total["total"] = max(total["total"], int(usage.get("totalTokens") or 0))
```

در DSH v4 هر `status/step_end` و هر `assistant/message` usage مربوط به **همان step** است:

```text
step 1: {input:606,  output:77,  cache:5888,  total:6571}
step 2: {input:204,  output:83,  cache:6400,  total:6687}
...
step 9: {input:177,  output:84,  cache:10368, total:10629}
```

جمع ۹ step = **۷۷٬۱۲۶** (input 3,992 + output 1,710 + cache 71,424)؛ `max` فقط **۱۰٬۶۲۹** (step 9) را برمی‌گرداند. `zstd_usage.js` همین جمع را درست انجام می‌داد؛ باگ در `extract_usage` بود.

**اثر زنجیره‌ای (قبل از اصلاح):**

- `state.stats.total_tokens` و گزارش پروژه ۷٫۲ برابر کمتر از واقعیت (۱۰٬۶۲۹ در برابر ۷۷٬۱۲۶).
- بودجه/`max` مصرف توکن بر اساس عدد کم‌شمار؛ ارزیابی هزینهٔ پروژه در `report.md` گمراه‌کننده.
- داشبورد zstd در این محور درست بود، اما session را از «جدیدترین فایل» می‌گرفت (بخش ۵٫۵) و به پروژه join نمی‌کرد.

**اصلاح انجام‌شده (فاز ۲):** `usage.aggregate_events` با کلید `(turn, step)`، حالت incremental/cumulative، dedupe و `extract_usage` مبتنی بر جمع stepها. جزئیات و fixtureها در [`PHASE2-RESULT-2026-12-09.md`](PHASE2-RESULT-2026-12-09.md).

### ۵٫۵. باگ session اشتباه

`dsh_usage.latest_session()` جدیدترین `session.v4.jsonl.zstd` را در `~/.dsh` پیدا می‌کند. در لحظهٔ گزارش:

- Dashboard: `deepseek.session = session-91d6dc72-…` (همین چت تعاملی).
- `healthcheck` state: `session-9ec30f9b-…`.
- `textstats` state: `session-427646d2-…` (زیر `D:\SepehrAI\dsh-home`).

هیچ‌کدام یکی نیستند. داشبورد نمی‌داند کدام session به کدام پروژه/مرحله تعلق دارد؛ حتی `health` که یک session موقت می‌سازد می‌تواند برای چند ثانیه «جدیدترین session» شود و داشبورد را به خود جلب کند. این نه یک باگ cosmetic، بلکه **عدم اتصال dashboard به Supervisor** است.

**اصلاح پیشنهادی:** `state.dsh_session` را به telemetry بده (endpoint یا scan stateها) و فقط sessionهای پروژه‌های فعال را با project_id نمایش بده؛ `DSH_HOME` هر پروژه را رعایت کن.

### ۵٫۶. باگ `error_pct`: ۱۰۰٪ کاذب

`telemetry._ollama` (`telemetry.py:222-233`):

```python
error_pct = model_errors * 100 / chat   # اگر chat>0
```

اما `model_errors` از **همهٔ** `MODEL_PATHS` می‌آید (`/api/show`, `/api/embed`, …) و denominator فقط `/api/chat` است. پروب `[F]`:

```text
chat=1  model_errors=1  displayed_error_pct=100.0
```

یک `/api/show` 404 (مثلاً app برای مدل نصب‌نشده) + یک `/api/chat` موفق = «۱۰۰٪ خطای مدل». این عدد در KPI و آستانهٔ هشدار استفاده می‌شود.

**اصلاح:** denominator = تعداد درخواست‌های همان family (یا `chat+show+embed`)، و نمایش جداگانهٔ خطای show/chat.

### ۵٫۷. self-traffic پنل

`OllamaProbe` هر ثانیه `/api/tags`, `/api/ps`, `/api/version` را می‌زند. `serverlog` این‌ها را در `requests.total` می‌شمارد (نه در heartbeat). در snapshot واقعی:

```text
requests.total = 162,571
chat = 1
tags = 55,495
ps = 53,532
version = 53,534
```

یعنی ~۹۹٫۹٪ «کل درخواست‌ها» مربوط به خود پنل است. این باعث می‌شود تحلیل «ترافیک اولاما» و لاگ سرور گمراه‌کننده شود. (heartbeat/BPM این مسیرها را حذف می‌کند، که خوب است.)

### ۵٫۸. رویدادهای تاریخی در بازهٔ ۲۴ساعته

`server_requests` و `events` فقط ۱۰۰/۲۴ مورد آخر را نگه می‌دارند؛ برای بازهٔ ۲۴ساعته، ECG و feed فقط آخرین لحظات را نشان می‌دهند، در حالی که نمودارهای سری از SQLite می‌آیند. SQLite هیچ event/judgement را ذخیره نمی‌کند. پس «۲۴ ساعت» برای ECG/feed واقعی نیست.

### ۵٫۹. جمع‌بندی Dashboard

| پرسش | پاسخ واقعی |
|---|---|
| وضعیت پروژهٔ X چیست؟ | داشبورد نمی‌داند؛ `state.json` می‌داند. |
| کدام step اجرا شد/کامیت شد؟ | داشبورد نمی‌داند. |
| مصرف توکن DSH چقدر است؟ | داشبورد چند برابر واقعیت می‌گوید. |
| کدام session مربوط به کدام پروژه است؟ | هیچ ارتباطی وجود ندارد. |
| داور زنده است؟ | بله، بر اساس probe. |
| کدام مدل‌ها نصب/لود شده‌اند؟ | بله، دقیق. |
| CPU/GPU/VRAM؟ | بله، تقریباً دقیق. |
| نرخ خطای مدل؟ | می‌تواند ۱۰۰٪ کاذب باشد. |

---

## ۶. حالت‌های شکست و مدیریت Exception

| # | شکست | مسیر | مدیریت فعلی | نتیجه |
|---|---|---|---|---|
| ۱ | Ollama/model قبل از اجرا | `preflight.check` | `phase=blocked`، `NEXT-ACTION`، بدون attempt | امن |
| ۲ | Ollama/model وسط اجرا | `runner._attempt` | `unreviewed`، **attempt مصرف می‌شود**، phase=blocked | نیاز به اصلاح |
| ۳ | DSH timeout | `exec_dsh` | `ExecResult(False,-1)` | verdict fail، attempt مصرف |
| ۴ | DSH exit≠0 | `exec_dsh` | فقط exit code؛ error خالی | gap مبهم |
| ۵ | DSH `type=error` (session unknown/…) | `exec_dsh` | نادیده گرفته می‌شود | خطای ریشه پنهان |
| ۶ | کلید API غایب | `exec_dsh` | `MISSING_CREDENTIAL` → `fatal` | phase=error |
| ۷ | session کهنه | `exec_dsh` | exit≠0، بدون پاک‌سازی ID | پروژه قفل |
| ۸ | commit شکست | `runner` | verdict=fail، status=failed | درست |
| ۹ | commit شکست | `loop` | verdict=**pass**، status=failed | ناسازگار |
| ۱۰ | git init شکست | `runner.run` | phase=error، **قبل از try/finally** | report نوشته نمی‌شود |
| ۱۱ | `state.json` خراب | `Store._load` | backup `.corrupt` + fresh | امن، ولی verdictها از دست می‌رود |
| ۱۲ | `activity.end` خطای دیسک | `activity.end` | هیچ try ندارد | می‌تواند Judge/run را crash کند |
| ۱۳ | `history.record` خطا | `History.record` | exception خفه می‌شود | تاریخچهٔ ۲۴h بی‌صدا ناقص |
| ۱۴ | `docs` خطا | `_record_attempt`/`_write_report` | try/except | امن |
| ۱۵ | `web`/panel port اشغال | `boot`/`serve` | child crash؛ boot ادامه می‌دهد | سرویس بی‌صدا غایب |
| ۱۶ | watch lock با PID reuse | `_acquire_lock` | فقط `pid_exists` | watch برای همیشه بالا نمی‌آید |
| ۱۷ | دو watcher/run هم‌زمان | هیچ‌جا | no lock | state/commit race |
| ۱۸ | `stats.executor_calls` غایب | `runner._attempt` | `+=` قبل از `setdefault` | KeyError → phase=error |
| ۱۹ | plan invalid در `run` | `Supervisor.__init__` | `SystemExit` | CLI exit با پیام، بدون گزارش |
| ۲۰ | `doctor` با config خراب | `Project` | JSONDecodeError catch نشده | traceback |

---

## ۷. تست‌ها

### ۷٫۱. نتیجهٔ واقعی اجرا

```text
$ python -m unittest discover -s tests -q
Ran 62 tests in 7.731s
OK
LASTEXITCODE=0
```

(یک اجرای قبلی با `Tee-Object` ظاهراً exit=1 نشان داد، ولی اجرای مستقیم با `$LASTEXITCODE` صفر است؛ artifact pipeline بود، نه شکست تست.)

### ۷٫۲. توزیع تست‌ها

| فایل | تعداد | پوشش |
|---|---:|---|
| `tests/test_supervisor.py` | 24 | validate، sandbox، gate، guard، preflight، runner-preflight، commit failure |
| `tests/test_telemetry.py` | 8 | activity metrics، serverlog، error rate، snapshot |
| `tests/test_watch.py` | 5 | fingerprint، settle/tick، blocked، judge down |
| `tests/test_mbt.py` | 7 | مدل GUI/Supervisor (model-based) |
| `tests/test_history.py` | 5 | record/series/prune، cost |
| `tests/test_proxy.py` | 5 | parserهای Ollama/OpenAI، log |
| `tests/test_health.py` | 4 | report، panel، full chain با mock |
| `tests/test_live_e2e.py` | 4 | `/live`، healthy/missing/down |
| **جمع** | **62** | |

### ۷٫۳. ناسازگاری تعداد تست در مستندات

| سند | عدد ادعاشده | وضعیت |
|---|---:|---|
| `CHECKLIST-audit.md` | ۵ | تاریخی/قدیمی |
| `docs/PHASE1-RESULT-2026-12-07.md` | ۳۱ | تاریخی |
| `docs/PHASE2-RESULT-2026-12-08.md` | ۳۵ | تاریخی |
| `docs/PHASE4-RESULT-2026-12-08.md` | ۴۴ | تاریخی |
| `docs/PHASE5-RESULT-2026-12-08.md` | ۴۹ | تاریخی |
| `docs/FINAL-REPORT-2026-12-08.md` | **۴۹** | **stale** (باید ۶۲ باشد) |
| `docs/INCIDENT-2026-12-08.md` | **۴۹** | **stale** |
| `docs/FIX-2026-12-08-connection.md` | ۶۲ | درست |
| `docs/REPORT-2026-12-08-connection-and-pars.md` | ۶۲ | درست |

نکته: PHASE4 حتی breakdown می‌دهد «۳۱ supervisor + ۴ telemetry + ۵ history + ۴ e2e = ۴۴»، در حالی که اکنون supervisor=24 و telemetry=8 است؛ پس فقط عدد کل کهنه نیست، توزیع هم عوض شده. علت: فایل‌های `test_health`/`test_mbt`/`test_watch`/`test_proxy` بعداً اضافه شده‌اند و مستندات به‌روز نشده‌اند.

### ۷٫۴. نقاط کور و مشکل ایزولاسیون

**پوشش‌نشده (نمونه):**

- `dsh_usage` و `zstd_usage.js` (باگ اصلی توکن هیچ تستی ندارد).
- `planner` (build/critique/coverage/write_plan).
- `runner._attempt` موفق/ناموفق واقعی (فقط preflight-block تست شده).
- `watch` با `running` / `unreviewed` (پروپ‌های این گزارش).
- `state._reconcile` با حذف/تغییر step.
- `docs.parse_discovered` و follow-up.
- `importer`/`sync`.
- `boot`/`weblaunch`.
- `serverlog` error_pct با show/chat.
- `history` + dashboard واقعی DSH.

**ایزولاسیون:**

- `tests/test_telemetry.py` در چند جا `telemetry.Telemetry()` می‌سازد؛ سازندهٔ `Telemetry` یک `History()` روی مسیر پیش‌فرض `logs/telemetry.sqlite` باز می‌کند و `prune()` اجرا می‌کند. یعنی **تست واحد روی DB واقعی اثر می‌گذارد** (ممکن است ردیف‌های قدیمی را حذف کند). این خلاف ادعای README («هیچ دادهٔ پروژه‌ای را لمس نمی‌کنند») است.
- `final_check.py` `activity` واقعی را می‌نویسد (قبل/بعد `act_mod.recent()` روی فایل واقعی است)، و در temp یک git repo می‌سازد؛ برای CI مناسب نیست.
- تست‌ها به `git` و `python` وابسته‌اند و `test_watch` فقط mock را صدا می‌زند؛ وابستگی واقعی به Ollama در تست‌های واحد وجود ندارد (به‌جز تست ایزوله‌نشدهٔ DB). با این حال، تست‌ها روی ماشین بدون `git` یا با DB قفل‌شده می‌توانند متفاوت رفتار کنند.

### ۷٫۵. تست سرتاسری واقعی

`health` (بخش ۴٫۵) تنها تستی است که واقعاً DSH + Ollama + panel را می‌سنجد و اینجا سبز شد. اما:

- `health` یک session موقت در `.dsh/sessions` می‌سازد و پاک نمی‌کند.
- `health` فقط «داور مرده» را به‌عنوان کنترل منفی تست می‌کند، نه «داور زنده‌ای که کار بد را رد کند».
- `health` به‌صورت پیش‌فرض در CI اجرا نمی‌شود (نیاز به Ollama/DSH/API key).

---

## ۸. فهرست باگ‌ها (شدت، شاهد، بازتولید، جهت اصلاح)

### P0 — قبل از هر توسعهٔ خودمختار

| ID | باگ | شاهد/بازتولید | جهت اصلاح |
|---|---|---|---|
| P0-1 | **نبود قفل per-project و race بین `run` و `watch`** | `watch._first_open_step` وضعیت `running` را برمی‌گرداند (پروب `[D]`)؛ `Store` فقط `threading.RLock` در همان process دارد؛ `watch`/`run` هیچ lock فایلی ندارند. | lock فایلی/OS-level با PID+commandline، `busy` state، و skip کردن stepهای `running`؛ watcher باید پروژهٔ دارای runner فعال را رد کند. |
| P0-2 | **`boot` همهٔ میزبان‌های DSH را می‌کشد** | `boot.py:74-95` تمام `DeepSeek Harness.exe` و `dsh.exe` را `Stop-Process` می‌کند؛ در `boot()` پیش‌فرض `kill_hosts=True`. | فقط پروسهٔ قبلیِ همان boot را با PID+marker بکش؛ برای میزبان کاربر تأیید صریح بگیر؛ `--no-kill` را پیش‌فرض امن کن. |
| P0-3 | **نبود scheduler/صف اجرا؛ `boot` فقط `watch` را بالا می‌آورد** | `boot.py:142-146` فقط `watch`؛ `watch.observe_project` فقط `loop.tick` (audit) صدا می‌زند، نه `runner`. همهٔ ۹ پروژه `done` هستند. | یک صف/زمان‌بند که پروژه‌های `pending` را با `run` اجرا کند؛ `watch` فقط نقش auditor داشته باشد؛ کنترل pause/resume. |

### P1 — دقت و قابلیت اتکا

| ID | باگ | شاهد/بازتولید | جهت اصلاح |
|---|---|---|---|
| P1-1 | **کم‌شماری usage در `extract_usage`** | `executor.py` قدیمی با `max`؛ healthcheck state=۱۰٬۶۲۹ ولی جمع stepها=۷۷٬۱۲۶؛ textstats state=۶۵٬۱۴۲ ولی session=۲۹۶٬۵۸۰. | جمع per-step با کلید `(turn,step)`، پشتیبانی cumulative، dedupe؛ fixture دوپیامی/چند session. |
| P1-2 | **داشبورد هیچ state پروژه‌ای ندارد** | `live.html` هیچ ارجاعی به `state.json`/project ندارد؛ `/api/live` فقط session جدیدترین فایل را می‌دهد. | endpoint `/api/projects` از `state.json`؛ join با session/usage؛ نمایش step/phase/commit/next-action. |
| P1-3 | **session کهنه پروژه را قفل می‌کند** | `dsh --session-id session-does-not-exist` → error/exit 1؛ `exec_dsh` آن را error نمی‌کند؛ `runner` ID را پاک نمی‌کند. | پارس `type=error`؛ در صورت «does not exist» یک‌بار ID را پاک کن و session جدید بساز؛ ledger event. |
| P1-4 | **attempt در قطع داورِ وسط اجرا مصرف می‌شود** | پروب `[A]`: `status=unreviewed attempts=1 phase=blocked`. | افزایش `attempts` را بعد از موفقیت داور/تصمیم ببر؛ یا در `unreviewed` آن را برگردان. |
| P1-5 | **`plan` می‌تواند plan نامعتبر بنویسد** | `cmd_plan` بعد از `write_plan` فقط coverage را چاپ و `return 2` می‌کند؛ `validate` بعداً رد می‌کند. | قبل از write، `validate`/coverage اجباری؛ نوشتن atomic با rollback؛ یا plan را در `.draft` نگه دار. |
| P1-6 | **watch، `unreviewed` را retry نمی‌کند** | پروب `[E]`: tick دوم unreviewed، tick سوم None. | `unreviewed` را مثل `judge_unavailable` در شرط ticked_fingerprint استثنا کن. |

### P2 — سازگاری/قابلیت اتکا

| ID | باگ | شاهد/بازتولید | جهت اصلاح |
|---|---|---|---|
| P2-1 | `loop` پس از شکست commit، `verdict=pass` می‌گذارد | پروب `[B]` | مثل runner `verdict=fail` و gap commit. |
| P2-2 | stepهای حذف‌شده از plan، orphan blocked می‌مانند | پروب `[C]`؛ `state.py:138-144` | حذف یا `archived` کردن؛ `counts` فقط plan steps را بشمار. |
| P2-3 | `dsh_usage` `DSH_HOME` را نمی‌شناسد | `dsh_usage.py:16`؛ پروژه‌های D: | `DSH_HOME`/config پروژه را رعایت کن؛ session discovery مشترک با importer. |
| P2-4 | `error_pct` می‌تواند ۱۰۰٪ کاذب باشد | پروب `[F]` | denominator درست + تفکیک show/chat. |
| P2-5 | خطای نوشتن activity می‌تواند run را crash کند | `activity.end` هیچ try ندارد؛ `preflight.check` هم قبل از try `run` است. | تمام نوشتن‌های telemetry/activity را non-fatal کن. |
| P2-6 | digest در runner فاقد inventory است | `runner.py:273-284` در برابر `loop.py:140` | inventory را مثل loop پاس بده. |
| P2-7 | runner با لیست خالی checks، `machine_ok=True` | `runner.py:252` | `bool(checks) and all(...)`؛ و validate defense-in-depth. |
| P2-8 | script executor از denylist/sandbox عبور می‌کند | `executor.py:121-148` | همان `blocked_command`/sandbox check را اعمال کن. |
| P2-9 | تست‌ها DB واقعی را باز/prune می‌کنند | `tests/test_telemetry.py` → `Telemetry()` → `History()` | fixture با `tmp_path`؛ `Telemetry` را تزریق‌پذیر کن. |
| P2-10 | سینک «دوطرفه» نیست | `sync.app_messages` هیچ‌جا صدا زده نمی‌شود؛ importer فقط desktop→app. | یا پیاده‌سازی app→desktop یا حذف ادعا/کد. |
| P2-11 | `state.json` برای UI ادعا شده ولی UI آن را نمی‌خواند | `state.py:1` + grep `live.html` | همان P1-2. |
| P2-12 | ECG/feed بازهٔ ۲۴h فقط ۱۰۰/۲۴ رویداد آخر است | `server_requests`/`events` در snapshot محدودند؛ SQLite رویداد ندارد | event table یا محدودکردن صریح بازه. |
| P2-13 | lock قدیمی watch با PID reuse | `watch.py:212-229` | PID + commandline + heartbeat. |
| P2-14 | boot سرویس‌ها را restart نمی‌کند؛ port conflict بی‌صداست | `boot._spawn` فقط Popen/log | healthcheck بعد از spawn + restart/backoff. |
| P2-15 | خطای DSH فقط exit code است | `exec_dsh`؛ `type=error` نادیده | پارس error events + نمایش stderr در gap/report. |
| P2-16 | `sync-all` برای پروژه‌های DSH_HOME غیرپیش‌فرض کار نمی‌کند | `sync.py` + configها | dsh_home پروژه را به importer بده. |

### P3 — مستندات/کد مرده/کیفیت

| ID | باگ | شاهد |
|---|---|---|
| P3-1 | تعداد تست‌ها در FINAL/INCIDENT کهنه (۴۹) | بخش ۷٫۳ |
| P3-2 | ردیف SQLite در FINAL کهنه (۶٬۴۲۹) | SQLite واقعی ۷۰٬۱۹۸ |
| P3-3 | BOM در goal | `Project.goal_text()` خروجی `\ufeff#` |
| P3-4 | `Supervisor.session_id`، `pause_flag`، `abort_flag` بلااستفاده | grep؛ هیچ setter/API ندارد |
| P3-5 | `pill()` در live.html بلااستفاده | فقط `setPill` صدا زده می‌شود |
| P3-6 | `metrics.process_usage`، `sync.app_messages`، `ui.port` بلااستفاده | grep |
| P3-7 | سه نسخه از `CHECK_TYPES`/`PHASE_FA`/`STATUS_FA` | `plan/planner/runner/docs/__main__` |
| P3-8 | `Store.log` بعد از آخرین save در loop ذخیره نمی‌شود | `loop.py:288` |
| P3-9 | `stats.executor_calls` قبل از setdefault increment می‌شود | `runner.py:214-224` |
| P3-10 | plan `phases` بعد از follow-up به‌روز نمی‌شود | `_append_steps` فقط steps |
| P3-11 | پنل متن ثابت `advisor` و `8771` دارد | `live.html:191-192` |
| P3-12 | `weblaunch` در نبود URL ممکن است در `readline` بلاک شود | `weblaunch.py:62-68` |
| P3-13 | `final_check` activity واقعی را آلوده می‌کند | `final_check.py:90-126` |
| P3-14 | `history` ستون‌های `ollama_up/model_count` را برنمی‌گرداند | `history.py:117-143` |
| P3-15 | `server.log` با probeهای خود پنل پر می‌شود | snapshot: 162k total در برابر chat=1 |

---

## ۹. کد تکراری، مرده و نیمه‌کاره

### کد مرده/بلااستفاده

- `Supervisor.session_id` (`runner.py:51`): ساخته می‌شود، هیچ‌جا خوانده/ذخیره نمی‌شود.
- `Supervisor.pause_flag` / `abort_flag` (`runner.py:48-49`): هیچ CLI/API برای set کردن وجود ندارد؛ `meta.paused/aborted` همیشه false است. «pause/abort» عملاً وجود ندارد.
- `live.html:465` تابع `pill()`: هیچ فراخوانی ندارد.
- `metrics.process_usage()` (`metrics.py:161`): فقط `process_usage_many` استفاده می‌شود.
- `sync.app_messages()` (`sync.py:67`): هیچ فراخوانی ندارد؛ ادعای سینک دوطرفه را پشتیبانی نمی‌کند.
- `config.ui.port` در `followup-test/config.json`: هیچ کدی نمی‌خواند.
- `sandbox.supported()` فقط در `final_check.py` استفاده می‌شود، نه در حلقه.
- `history.close()` فقط در تست.

### کد تکراری

- `PHASE_FA` در `__main__.py`، `runner.py`، `docs.py`.
- `STATUS_FA` در `__main__.py` و `docs.py`.
- `CHECK_TYPES` در `plan.py`، `planner.py`، `runner._validate_proposed`.
- منطق «سه مرحله/پلن» در `planner.PLANNER_SYSTEM` و `normalise` (۳ فاز × ۴ step، در حالی که prompt می‌گوید ۳×۳ = ۹؛ normalise تا ۱۲ step می‌پذیرد).
- session discovery در `dsh_usage.latest_session` و `importer.find_session` (یکی `DSH_HOME` را نمی‌فهمد).
- `build_digest` دو فراخوانی متفاوت (runner بدون inventory، loop با inventory، health با inventory).

### نیمه‌کاره

- **سینک دوطرفه:** فقط import یک‌طرفه؛ `app_messages` مرده.
- **Pause/Abort:** فیلدها هستند، کنترل نیست.
- **follow-up phases:** steps append می‌شوند ولی `phases`/coverage به‌روز نمی‌شوند.
- **داشبورد پروژه:** `state.json` برای UI ادعا شده، اما UI فقط telemetry را می‌خواند.
- **دو runtime DSH:** نسخهٔ rc.2 روی D: با home جدا، بدون مسیر مهاجرت/یکسان‌سازی.
- **مدل‌های چندگانهٔ planner:** `DEFAULT_MODEL=deepseek-flash` معتبر است (تأیید با `/models`), اما planner از DSH استفاده نمی‌کند و یک مسیر LLM جدا با هزینه/لاگ جدا است.

---

## ۱۰. شکاف‌های «Autonomous Software Engineering Supervisor»

برای تبدیل این پروژه به چیزی که در ابتدا توصیف شد، این قابلیت‌ها هنوز وجود ندارند:

1. **Goal intake خودکار:** کاربر باید `init` بزند و `goal.md` را دستی پر کند؛ ورودی طبیعی/چت به پروژه تبدیل نمی‌شود.
2. **Scheduler/Queue:** `run` فقط یک پروژه را اجرا می‌کند و `boot` آن را شروع نمی‌کند؛ هیچ صف/اولویت/موازی‌سازی/retry سراسری نیست.
3. **Project state API:** داشبورد نمی‌تواند phase/step/commit/next-action را ببیند؛ تنها `status` CLI وجود دارد.
4. **Concurrency control:** قفل per-project نیست؛ `run`/`watch`/`loop` می‌توانند هم‌زمان state را خراب کنند.
5. **Session recovery:** ID کهنه پروژه را قفل می‌کند؛ session چندگانه/چند home مدیریت نمی‌شود.
6. **Human approval/control:** نه pause واقعی، نه approve/reject، نه cancel؛ `approval_policy=never` فقط برای DSH است.
7. **Final acceptance:** مرحله `done` یعنی همهٔ stepها pass شده‌اند، نه اینکه خروجی نهایی توسط انسان/داور تأیید شده باشد.
8. **Trustworthy dashboard:** توکن/هزینه/نرخ خطا/رویداد تاریخی قابل اتکا نیستند؛ session به پروژه join نیست.
9. **Observability DSH:** tool callها/خطاهای میانی در digest/ledger نیستند؛ فقط final text + files + checks.
10. **Test harness واقعی:** باگ اصلی usage تست ندارد؛ تست‌ها به DB واقعی/activity واقعی دست می‌زنند.

---

## ۱۱. توصیهٔ فاز ۱ (به ترتیب، بدون اجرا در این فاز)

1. **P0-1:** قفل per-project + `busy` state؛ `watch` باید step `running` را رد کند؛ یک `run`/`loop` هم‌زمان ممنوع.
2. **P0-2:** `boot` فقط پروسهٔ خودش را بکشد؛ kill میزبان DSH را پشت تأیید صریح ببر.
3. **P1-1:** تجمیع usage را درست کن؛ تست fixture با session دوپیامی؛ SQLite/هزینه را بازسازی کن.
4. **P1-2 / P2-11:** `/api/projects` + join `state.json` با session/usage؛ یک «Project dashboard» واقعی.
5. **P1-3:** پارس `type=error`، پاک‌سازی session کهنه و retry خودکار.
6. **P1-4 / P2-1:** semantics `attempts` و `verdict` را بین `run`/`loop` یکسان کن.
7. **P1-5:** plan را قبل از write validate/coverage کن؛ rollback اتمیک.
8. **P2-9:** تست‌ها را از DB/activity واقعی جدا کن؛ fixture با `tempfile.TemporaryDirectory()`.
9. **P2-3 / P2-16:** `DSH_HOME` را در usage/sync/importer یکسان کن؛ پروژه‌های D: را migrate یا حذف کن.
10. **مستندات:** یک «وضعیت واقعی» واحد بساز؛ اعداد ۴۹/۴۴/۶٬۴۲۹ را با ۶۲/۷۰k جایگزین کن.

---

## ۱۲. پیوست: دستورهای بازتولید

```powershell
# ۱) تست واحد
python -m unittest discover -s tests -q

# ۲) تست سلامت واقعی
python -m supervisor health --model qwen3:4b

# ۳) پروب‌های state/رفتار
python _e2e\phase0_probe.py

# ۴) usage واقعی یک session (نمونه)
node supervisor\zstd_usage.js "C:\Users\Arash\.dsh\sessions\...\session.v4.jsonl.zstd"

# ۵) مقایسه با state پروژه
python -c "import json;print(json.load(open(r'projects/healthcheck/state/state.json',encoding='utf-8'))['stats'])"

# ۶) داشبورد
python -c "import json,urllib.request;d=json.load(urllib.request.urlopen('http://127.0.0.1:8771/api/live?seconds=60'));print(d['deepseek']['session'],d['deepseek']['tokens'])"

# ۷) SQLite
python -c "import sqlite3;c=sqlite3.connect('logs/telemetry.sqlite');print(c.execute('select count(*),min(ts),max(ts) from samples').fetchone())"

# ۸) session کهنه
dsh --profile headless --json --session-id session-does-not-exist-0000 "say DONE"
```

---

## ۱۳. جمع‌بندی نهایی

- **آنچه ساخته شده، بی‌ارزش نیست:** یک موتور اجرای مرحله‌ای با gate ماشینی، داوری محلی، commit و audit trail که واقعاً کار می‌کند (۶۲ تست + health واقعی).
- **آنچه ساخته نشده، همان چیزی است که «Supervisor خودمختار» را می‌سازد:** کنترل هم‌زمانی، صف اجرا، وضعیت قابل‌مشاهدهٔ پروژه، session پایدار/قابل‌بازیابی، و داشبورد متصل به truth.
- **خطرناک‌ترین یافته:** `boot` می‌تواند میزبان DSH را بکشد و `run`/`watch` می‌توانند هم‌زمان state را خراب کنند. قبل از هر Agent جدید، این دو باید حل شوند.
- **گمراه‌کننده‌ترین یافته (تصحیح فاز ۲):** `state.stats` توکن را کم‌می‌شمرد (۷۷٬۱۲۶ واقعی در برابر ۱۰٬۶۲۹ ثبت‌شده)؛ داشبورد zstd در این محور درست بود، ولی session را از جدیدترین فایل می‌گرفت و به پروژه join نمی‌کرد. هر دو در فاز ۲ اصلاح شدند.
- **فاز صفر کامل شد:** معماری، جریان داده، حالت‌های شکست، تست واقعی، SQLite، session و فهرست باگ‌ها مستند شدند. هیچ کد production تغییر نکرد.
