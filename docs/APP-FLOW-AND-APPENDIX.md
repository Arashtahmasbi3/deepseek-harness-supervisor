# ناظر DeepSeek — جریان کار، روش‌های ارتباط، اجرا و محدودیت‌ها

**نسخه:** پس از بازبینی دوم (commit پایه `f4b8a0c` + اصلاحات `fix/review-2`)  
**تاریخ:** 2026-12-10  
**مخزن:** `deepseek-harness-supervisor`  
**هدف:** یک ناظر مستقل که DeepSeek Harness را در چرخهٔ بسته مدیریت می‌کند؛ نه جایگزین آن.

---

## ۱. تصویر کلی

```mermaid
flowchart TD
    U[کاربر: هدف] --> I[Intake / start]
    I --> G{Goal تأیید شد؟}
    G -- نه --> A1[تأیید Goal توسط انسان]
    A1 --> P[Planner: پیش‌نویس Plan + Acceptance]
    G -- بله --> P
    P --> Q{Plan معتبر و تأییدشده؟}
    Q -- نه --> A2[تأیید Plan / اصلاح پلن]
    A2 --> P
    Q -- بله --> R[run: قفل پروژه + Load State]
    R --> H{Health: DSH / Ollama / Git آماده؟}
    H -- نه --> X[توقف با پیام روشن]
    H -- بله --> S[شروع مرحله]
    S --> D[DSH Session / Adapter]
    D --> E[رویدادها + Session ID]
    E --> T[Acceptance + Command Checks + Judge]
    T --> V{قبول؟}
    V -- بله --> C[Git Commit]
    C --> N{مرحله بعدی؟}
    N -- بله --> S
    N -- نه --> F{Follow-up جدید؟}
    F -- بله --> A2
    F -- نه --> Z[پایان: done + گزارش/شواهد]
    V -- نه --> B[Retry با خطاهای دقیق]
    B --> K{سقف تلاش/زمان/توکن؟}
    K -- نه --> S
    K -- بله --> CORR[Closed-loop correction]
    CORR --> V2{اصلاح شد؟}
    V2 -- بله --> C
    V2 -- نه --> HU[needs_human / Blocked]
    HU --> Z2[گزارش و شواهد برای انسان]
```

---

## ۲. جریان دقیق: از دستور کاربر تا پایان

### گام ۱ — ورود هدف

فرمان‌ها:

```powershell
python -m supervisor start --project my-app --text "هدف دقیق..."
# یا:
python -m supervisor intake --project my-app --text "..."
```

- `start` هدف را می‌گیرد، Goal را می‌سازد و **Goal را تأیید می‌کند** (چون کاربر خودش فرمان را داده است).
- `intake` فقط Goal و سؤال‌های تکمیلی می‌سازد؛ تأیید جدا لازم است.
- هیچ کد اجرایی در این گام اجرا نمی‌شود.

### گام ۲ — ساخت Plan و Acceptance

```powershell
python -m supervisor plan --project my-app
# سپس:
python -m supervisor approve --project my-app --goal
python -m supervisor approve --project my-app --plan
```

- Planner از `planner.py` استفاده می‌کند و پلن را به `plan.json` می‌نویسد.
- `AcceptanceStore` یک snapshot از acceptance هر مرحله در `projects/<name>/acceptance/` می‌سازد.
- `plan_hash` پس از تأیید ذخیره می‌شود؛ هر تغییر در `plan.json` تأیید را باطل می‌کند.
- پلن بدون تأیید صریح اجرا نمی‌شود (`intake.gate`).

### گام ۳ — اجرای اصلی

```powershell
python -m supervisor run --project my-app
```

`Supervisor`:

1. قفل فایلی پروژه را می‌گیرد (`run`/`loop`/`watch`/`retry` مشترک).
2. `state.json` و `plan.json` را می‌خواند.
3. `intake.gate` را بررسی می‌کند: Goal، Plan، hash.
4. Judge/Ollama و Git/workspace را آماده می‌کند.
5. برای هر مرحله:
   - Session ذخیره‌شده را می‌خواند (اگر persistent باشد).
   - DSH را با prompt ساختاریافته صدا می‌زند.
   - رویدادها و Session ID را ثبت می‌کند.
   - acceptance/checks را اجرا می‌کند.
   - داور مستقل (Ollama) رأی می‌دهد؛ رد با confidence بالا → `needs_human`.
   - git commit فقط بعد از قبول ماشینی/داور.
6. اگر چک رد شود:
   - خطاها از `checks` به `record.reason/gaps` منتقل می‌شوند؛
   - attempt بعدی همان خطاها را در prompt می‌بیند؛
   - پس از سقف تلاش، ClosedLoopCorrector وارد می‌شود.
7. اگر همهٔ مراحل pass شوند: `phase=done`، گزارش `state/report.md` و evidence ساخته می‌شود.
8. اگر follow-up پلن را تغییر دهد: `plan` جدید تا تأیید انسان اجرا نمی‌شود.

### گام ۴ — مشاهده و تأیید

```powershell
python -m supervisor panel          # پنل محلی
python -m supervisor status --project my-app
python -m supervisor mark-ready --project my-app
```

- پنل: `http://127.0.0.1:8771` (یا پورت داده‌شده).
- `/live` وضعیت پروژه، step، Session، مصرف، event/evidence و `needs_human` را نشان می‌دهد.
- `POST /api/approve` فقط با `X-Panel-Token`، Host loopback و Origin loopback.
- `mark-ready` سیگنال یک‌بارمصرف `READY-FOR-REVIEW` می‌سازد؛ watch بعد از داوری آن را مصرف می‌کند.

### گام ۵ — انتشار

```powershell
python -m supervisor release --project my-app --prepare --task t1 --revision r1
python -m supervisor release --project my-app --commit "fix" --step s1 --task t1 --revision r1
python -m supervisor release --project my-app --approve-hash <full-sha>
```

- `release --commit` بدون `--step` و بدون تست اجراشده رد می‌شود.
- `--approve-hash` فقط همان commit را تأیید می‌کند؛ خودش push نمی‌کند.
- push/merge/deploy خودکار وجود ندارد؛ انسان باید اجرا کند.

---

## ۳. روش‌های ارتباط

### ۳.۱ Supervisor ↔ DSH (مسیر اصلی)

```text
Supervisor
  └─ AgentCommunicationLayer
       ├─ MessageQueue (SQLite: queued/sent/acknowledged)
       ├─ SessionManager (sessionId, workspace, DSH_HOME, profile)
       └─ DSHAdapter (stdio)
            └─ dsh --profile sdk
                 JSON-RPC newline-delimited
```

پیام‌های واقعی:

| جهت | متد/رویداد | کاربرد |
|---|---|---|
| Supervisor → DSH | `initialize` | cwd/provider/model/approvalRequests |
| Supervisor → DSH | `session/query` | ارسال Task/Revision |
| Supervisor → DSH | `session/resume` | ادامهٔ Session ذخیره‌شده |
| DSH → Supervisor | `session.status` | running / idle |
| DSH → Supervisor | `session.event` | turn/step/assistant/tool/usage |
| Supervisor → DSH | `shutdown` | پایان پروسه |

قابلیت‌های تأییدشده:

- دو Turn روی یک Session.
- ارسال فرمان دوم **در حین اجرا** (در صف قرار می‌گیرد؛ interrupt نیست).
- Resume بعد از restart پروسه.
- رویدادهای زنده.

محدودیت‌ها:

- SDK **prompt cancel** ندارد؛ توقف واقعی = بستن پروسه.
- Resume نیازمند همان `DSH_HOME`، workspace و profile است.
- Session registry قبل از resume اعتبارسنجی می‌کند.
- اگر `adapter=persistent` باشد، همهٔ تلاش‌های یک پروژه باید یک Session داشته باشند.

### ۳.۲ مسیر fallback

```text
Supervisor → dsh --profile headless --json
```

- برای پروژه‌های قدیمی یا وقتی persistent در دسترس نیست.
- `--session-id` برای ادامه؛ خروجی پس از پایان Turn خوانده می‌شود.
- این مسیر رویداد زندهٔ SDK ندارد؛ fallback است، نه مسیر اصلی.

### ۳.۳ Supervisor ↔ Ollama

```text
Supervisor → HTTP 127.0.0.1:11434 → qwen3:4b
```

- Judge محلی برای رأی مشورتی/کیفی.
- رد داور با confidence بالاتر از آستانه → `needs_human`.
- قطع داور باعث `unreviewed` می‌شود، نه pass.

### ۳.۴ Supervisor ↔ Panel/UI

```text
Browser → 127.0.0.1:8771
  GET  /api/projects
  GET  /api/live
  GET  /api/live/stream (SSE)
  POST /api/approve (X-Panel-Token + loopback Origin/Host)
```

- پنل فقط نمایش/تأیید است؛ منبع حقیقت `state.json` و ledger است.
- هیچ CORS wildcard یا دسترسی remote اضافه نشده است.

### ۳.۵ ارتباط بین Agentها

- `AgentMessage` و queue پایدار برای Task/ACK/Revision.
- `Corrector` بازخورد ساختاریافته را به همان Session می‌فرستد.
- `ReviewBoard`/multi-agent در صورت فعال بودن، رأی تخصصی می‌دهد.

---

## ۴. اجرا و راه‌اندازی

### پیش‌نیازها

- Python 3.10+
- `dsh` نصب‌شده (نسخهٔ بررسی‌شده: `0.2.2-rc.5`)
- Ollama و مدل `qwen3:4b`
- Git
- `DEEPSEEK_API_KEY` در `.env` یا محیط

### اجرای سریع

```powershell
# 1) بررسی زنجیره
python -m supervisor health --model qwen3:4b

# 2) ساخت پروژه
python -m supervisor init --project my-app --mode dsh

# 3) هدف + پلن
python -m supervisor start --project my-app --text "هدف دقیق..."

# 4) تأیید پلن
python -m supervisor approve --project my-app --goal
python -m supervisor approve --project my-app --plan

# 5) اجرا
python -m supervisor run --project my-app

# 6) پنل
python -m supervisor panel
```

### حالت‌های اجرا

| فرمان | کاربرد |
|---|---|
| `run` | اجرای کامل پروژه تا پایان/blocked |
| `loop` | یک tick دستی |
| `watch` | نظارت دوره‌ای؛ فقط پروژهٔ enabled + READY |
| `scheduler` | صف پروژه‌ها و اجرای خودکار اختیاری |
| `agent` | تعامل مستقیم با Producer/Session |
| `health` | آزمون سرتاسری DSH/Ollama/panel |

---

## ۵. داده‌ها و شواهد

```text
projects/<name>/
  config.json
  goal.md
  plan.json
  acceptance/
    index.json
    <step>.json
    tests/<step>/test_*.py
  workspace/
  state/
    state.json
    events.jsonl
    evidence/<step>/<attempt>/
    test-runs/<run>/
    report.md
    ESCALATION.md
```

- `state/evidence` و `acceptance/` بیرون workspace هستند.
- تغییر acceptance 또는 آزمون بیرونی = شکست امنیتی.
- `events.jsonl` رویدادهای Producer را نگه می‌دارد.
- پنل از همین داده‌ها می‌خواند، نه ادعای مدل.

---

## ۶. محدودیت‌های فعلی (صادقانه)

1. **Windows CI** تنظیم شده، اما هنوز روی GitHub Actions اجرا و تأیید نشده است.
2. **SDK cancel** ندارد؛ توقف Turn = بستن پروسه.
3. **Browser automation** وجود ندارد؛ DSH Browser UI یک رابط کاربری است، نه transport کنترل.
4. **Visual failure → Session** به‌طور کامل بسته نشده؛ Playwright تشخیص/شواهد می‌دهد اما چرخهٔ اصلاح بصری end-to-end آزمون نشده است.
5. **پنل** شمارندهٔ صف را ثابت `0` نشان می‌دهد؛ query واقعی صف باقی مانده است.
6. **Read APIs** بدون token هستند؛ فقط `POST /api/approve` توکن دارد. سرور loopback است، اما برای مدل چندکاربره کافی نیست.
7. **Acceptance نهایی** (۱۱ معیار در یک اجرای تازه + سه اجرای پیاپی Windows) هنوز به‌عنوان یک فرمان واحد وجود ندارد.
8. **Docker/sandbox** در نبود Docker fail-closed است، اما تست نفوذ کامل container انجام نشده است.
9. **token cap** پیاده شده، اما تست اجباری اتمام token اجرا نشده است.
10. **پروژه‌های قدیمی** بدون `dsh_home` ممکن است از home مشترک استفاده کنند؛ migration خودکار انجام نشده است.

---

## ۷. تارگت نهایی (مسیر پیشنهادی)

```text
امروز:
  [x] چرخهٔ واقعی DSH: query/resume/events
  [x] اصلاح واقعی با DSH
  [x] acceptance بیرونی + hash
  [x] judge veto → human
  [x] evidence per attempt
  [x] sandbox fail-closed
  [x] release guard
  [x] panel token/approval API

مرحلهٔ بعد (P0):
  [ ] acceptance command روی پروژهٔ تازه
  [ ] سه اجرای پیاپی Windows
  [ ] اجرای CI ویندوز/لینوکس
  [ ] visual failure → same Session

مرحلهٔ بعد (P1):
  [ ] queue واقعی در پنل
  [ ] read API token
  [ ] real Docker escape test
  [ ] token exhaustion test
  [ ] legacy DSH_HOME migration

مرحلهٔ بعد (P2):
  [ ] live panel برای رویدادهای DSH با جزئیات
  [ ] release remote محلی + approval audit
```

### معیار «آمادهٔ پذیرش»

- ۱۱ معیار در یک اجرای تازه با شواهد.
- دو شرط: آزمون غیرقابل‌تغییر + یک نویسنده.
- سه اجرای موفق Windows.
- هیچ S0/S1 و هیچ یافتهٔ باز بدون تصمیم.

---

## پیوست الف — نمونهٔ اجرای واقعی

```text
python -m supervisor run --project review2-e2e

[supervisor] project=review2-e2e executor=dsh judge=qwen3:4b steps=1
phase=تمام شد  همه مراحل تأیید شدند
  fix-add قبول  verdict=pass commit=53498c0
```

- ورودی: `calc.add` که تفریق می‌کرد.
- DSH واقعی فایل را اصلاح کرد.
- check ماشینی و داور قبول کردند.
- commit ثبت شد.
- شواهد: `artifacts/review2/e2e-result.json`

## پیوست ب — نمونهٔ شکست و بازخورد

تست unit در `tests/test_review2.py` ثابت می‌کند وقتی verdict داور خالی است،
`_finish_attempt` متن خطای check را در `gaps` و `reason` نگه می‌دارد و به prompt
تلاش بعدی می‌رساند. این همان شکافی بود که در بازبینی دوم گزارش شد.

## پیوست د — اصلاحات بازبینی دوم

۱۰ یافتهٔ بازبینی دوم در شاخهٔ `fix/review-2` اصلاح شد؛ جزئیات: [`REVIEW-2-FIXES.md`](REVIEW-2-FIXES.md).

- بازخورد خطای check در `record.reason/gaps` حفظ می‌شود.
- Corrector از همان Store اجرای Runner استفاده می‌کند و phase=done فقط با همهٔ مراحل passed.
- آزمون‌های پذیرش بیرونی hash و روی کپی تمیز اجرا می‌شوند.
- تلاش‌های persistent از Session ذخیره‌شده و `session/resume` استفاده می‌کنند.
- `DEEPSEEK_API_KEY` فقط به پروسهٔ DSH می‌رسد.
- command checkها argv و بدون shell اجرا می‌شوند.
- `release --commit` نیازمند `--step` و تست است؛ `--approve-hash` اضافه شد.
- `READY-FOR-REVIEW` مصرف می‌شود و `mark-ready` دارد.
- پیش‌فرض‌های quality امن شدند.
- تست وابسته به نصب `dsh` مستقل شد.

اجرای واقعی مسیر اصلی:

```text
python -m supervisor run --project review2-e2e2

[supervisor] project=review2-e2e2 executor=dsh judge=qwen3:4b steps=1
phase=تمام شد  همه مراحل تأیید شدند
  fix-add قبول  verdict=pass commit=fe10d8d
```

تست کامل: **212 tests OK**.

## پیوست ج — تصمیم معماری

- **مسیر اصلی:** SDK stdio JSON-RPC با Session پایدار.
- **مسیر جایگزین:** headless.
- **Browser UI:** فقط مشاهده/تعامل انسانی، نه کنترل Supervisor.
- **منبع حقیقت:** state/ledger؛ پنل فقط نمایش.
- **انتشار:** فقط با تأیید انسان و hash مشخص؛ بدون push/merge/deploy خودکار.
