# چک‌لیست طراحی و توسعه — ناظر DeepSeek

**منبع:** «تحلیل و نقشه راه ناظر DeepSeek» (Dec 10, 2026 · @Someone)  
**مبنای بررسی سند:** commit ذکرشده در سند: `6ef39c2`؛ وضعیت «فعلی» زیر بر اساس مخزن حاضر و شواهد فازهای قبلی است، نه فرض.  
**نوع سند:** چک‌لیست طراحی، توسعه و پذیرش — **هیچ کد production در این مرحله تغییر نکرد.**  
**قاعده:** هر بند فقط با شاهد اجراشده «انجام‌شده» علامت می‌خورد؛ ادعای مدل، README یا unit test سبز به‌تنهایی شاهد پذیرش نیست.

---

## ۰. هدف و دامنه

محصول یک **ناظر مستقل** است که DeepSeek Harness (DSH) را در چرخهٔ بسته مدیریت می‌کند و جایگزین DSH نمی‌شود:

```text
هدف → برنامه → اجرا → نظارت زنده → آزمون مستقل
    → داوری → اصلاح → تأیید انسانی → انتشار کنترل‌شده
```

دامنهٔ این چک‌لیست:

- طراحی مرزهای Supervisor / DSH / Producer / Reviewer / Test / Release.
- پیاده‌سازی فازهای ۰ تا ۹ و آزمون پذیرش نهایی مطابق سند.
- شواهد، قفل‌ها، وضعیت، امنیت، آزمون و UI.
- Definition of Ready / Done و ترتیب اجرا.

خارج از دامنه:

- تغییر رفتار DSH یا مدل‌ها.
- ساخت UI جدید به‌جای گسترش `ollama_panel.py` / `live.html`.
- جایگزینی DSH با Supervisor.
- انتشار خودکار، deploy یا push بدون تأیید انسان.

---

## ۱. معیارهای پذیرش نهایی (۱۱ + ۲ شرط)

| # | معیار | وضعیت پایهٔ فعلی | فاز مسئول |
|---:|---|---|---|
| ۱ | دریافت هدف و ساخت Plan | 🟡 بخشی: `intake` + `approve` + `plan` موجود؛ پذیرش جداگانه و hash پلن کامل نیست | ۶ |
| ۲ | تغییر واقعی توسط DeepSeek | 🟡 اتصال SDK اثبات شده، اما Runner پیش‌فرض headless است و مسیر واقعی DSH در Runner end-to-end اثبات نشده | ۳ |
| ۳ | مشاهدهٔ زندهٔ اجرا | ⬜ پنل رویدادهای DSH/صف را نشان نمی‌دهد | ۴، ۹ |
| ۴ | اجرای تست مستقل | 🟡 TestOrchestrator و Playwright داریم؛ آزمون پذیرش بیرون workspace و غیرقابل‌تغییر کامل نیست | ۲، ۷ |
| ۵ | کشف نقص عمدی | 🟡 fixture واقعی در `tests/test_correction.py` داریم، اما همان معیار «add غلط» در Runner واقعی اثبات نشده | ۲، ۵ |
| ۶ | ارسال گزارش به همان Session | 🟡 `AgentCommunicationLayer` و Revision داریم؛ گزارش Correction با DSH واقعی در همان Session تأیید نشده | ۳، ۵ |
| ۷ | اصلاح توسط DeepSeek | 🟡 ClosedLoopCorrector با FakeProducer تست شده؛ DSH واقعی برای فیکس تست نشده | ۵ |
| ۸ | اجرای دوبارهٔ تست‌ها | ✅ TestOrchestrator/Verifier و regression tests | ۵، ۷ |
| ۹ | ثبت نتیجه و شواهد | 🟡 state/report/agent-events داریم؛ ساختار `state/evidence/<step>/<attempt>` و hash آزمون‌ها کامل نیست | ۷ |
| ۱۰ | بازیابی Session پس از Restart | 🟡 SDK `session/resume` در Integration Audit اثبات شد؛ kill وسط Turn و ادامهٔ Runner اثبات نشده | ۴ |
| ۱۱ | عدم انتشار بدون تأیید انسان | 🟡 ReleaseManager از push/merge/deploy جلوگیری می‌کند؛ مسیر publish با تأیید hash و remote محلی وجود ندارد | ۸ |

### دو شرط پیشنهادی سند

- [ ] **آزمون معیار ۵ باید آزمونی باشد که DSH نتواند تغییرش دهد.**  
  شاهد لازم: آزمون پذیرش در `projects/<name>/acceptance/`، hash قبل/بعد، اجرای روی کپی تمیز، رد تغییر.
- [ ] **هیچ دو پروسه‌ای هم‌زمان وضعیت یک پروژه را ننویسند.**  
  شاهد لازم: قفل مشترک `run`/`loop`/`watch`/`retry`/`reset` + تست هم‌زمانی واقعی.

> تا وقتی این دو شرط و ۱۱ معیار با شواهد در یک اجرای سرتاسری برقرار نشوند، وضعیت نهایی «پذیرفته» نیست.

---

## ۲. اصول طراحی (Non-negotiable)

- [ ] **Supervisor جایگزین DSH نیست؛** فقط چرخه، شواهد، تأیید و کنترل را مدیریت می‌کند.
- [ ] **یک منبع حقیقت برای وضعیت:** `state.json` + ledger؛ پنل فقط نمایش می‌دهد.
- [ ] **یک نویسنده در هر پروژه:** قفل فایلی با PID/start-time، تشخیص قفل مرده.
- [ ] **هر تغییر وضعیت رویدادمحور و قابل بازیابی** است.
- [ ] **هر Task/Session/Revision شناسهٔ یکتا** دارد و نتیجه به همان شناسه برمی‌گردد.
- [ ] **هر ادعای «قبول» شاهد ماشینی** دارد؛ رأی مدل به‌تنهایی قبول نمی‌کند.
- [ ] **آزمون پذیرش از workspace جدا** و برای Producer غیرقابل‌تغییر است.
- [ ] **هر فرمان/جلسه/فایل حساس** لاگ و کنترل دسترسی دارد.
- [ ] **هیچ secret** در prompt، log، evidence یا commit نیست.
- [ ] **هیچ push/merge/deploy خودکار**؛ انتشار فقط با تأیید انسان و hash commit.
- [ ] **هر خطا/Timeout/کرش** مسیر بازیابی یا ارجاع به انسان دارد.
- [ ] **همهٔ تست‌ها روی Windows و Linux** قابل اجرا هستند؛ skip فقط با دلیل ثبت‌شده.
- [ ] **هیچ تستی برای سبز شدن، حذف/ضعیف/skip نمی‌شود.**
- [ ] **توسعهٔ خود Supervisor با Supervisor** تا پایان فاز ۲ انجام نمی‌شود.

---

## ۳. معماری مرجع و مسئولیت‌ها

```text
┌──────────────────────────────────────────────────────────────┐
│ Supervisor                                                   │
│  state/ledger  locks  scheduler  policy  evidence  UI       │
└───────────────┬───────────────────────────────┬──────────────┘
                │                               │
                ▼                               ▼
      AgentCommunicationLayer            Test/QA Layer
      ├─ SessionManager                  ├─ TestOrchestrator
      ├─ MessageQueue (SQLite)           ├─ Playwright probe
      └─ ProducerAdapter                 └─ acceptance + evidence
           ├─ DSHAdapter (SDK stdio)
           └─ HeadlessAdapter (fallback)
                │
                ▼
        DeepSeek Harness Session
```

| لایه | مسئولیت | نباید انجام دهد |
|---|---|---|
| `supervisor/runner.py` | مدیریت Turn، بررسی، commit | جزئیات wire DSH |
| `agent_adapters.py` | فقط transport/session DSH | تصمیم کیفیت یا policy |
| `agent_comm.py` | Task/Result/ACK/صف | اجرای مدل |
| `agent_queue.py` | پیام پایدار/retry/DLQ | تصمیم کسب‌وکار |
| `correction.py` | Issue → Revision → verify | تغییر تست یا scope |
| `test_orchestrator.py` | انتخاب و اجرای تست | تولید کد |
| `release.py` | branch/commit/rollback | push/merge/deploy |
| `ollama_panel.py` | نمایش | منبع حقیقت مستقل |

### تصمیم‌های معماری که باید ثبت شوند

- [ ] انتخاب `executor.adapter`: `dsh` (SDK persistent) در برابر `headless` (fallback)؛ پیش‌فرض امن.
- [ ] جدا بودن `DSH_HOME` ناظر از `DSH_HOME` رابط وب.
- [ ] مالکیت Session: کدام PID، کدام Run، کدام Project.
- [ ] قرارداد Event/Message و نسخهٔ آن.
- [ ] محل evidence و acceptance و سیاست retention.
- [ ] سیاست approve/needs_human و آستانهٔ confidence.
- [ ] سیاست network/sandbox و رفتار وقتی sandbox در دسترس نیست.
- [ ] سیاست publish و remote محلی/تأیید hash.

---

## ۴. چک‌لیست فاز ۰ — خط مبنا و شناخت DSH

### طراحی

- [ ] دامنهٔ دقیق DSH نصب‌شده: `--profile`, `--json`, `--session-id`, `--permission-mode`, `--approval-policy`.
- [ ] تفکیک **Browser UI** از **Browser automation**؛ هیچ‌کدام جای JSON-RPC کنترل Producer نیست.
- [ ] تعریف «شاهد خام» برای هر ادعا: فایل/فرمان/خروجی، بدون secret.

### توسعه

- [ ] تست‌ها، `validate` همهٔ پروژه‌ها و `health --model qwen3:4b` روی Windows با خروجی ثبت‌شده.
- [ ] `Integration Audit` و `DSHAdapter` در مخزن (زیر `experiments/` اگر رفتار production تغییر نمی‌کند) یا ثبت صریح نبودشان.
- [ ] DSH_HOME/workspace موقت: نسخه، قالب رویدادها، ساخت/ادامهٔ Session، پیام دوم حین Turn، لغو، permission/approval.
- [ ] نمونهٔ خام رویدادها در `tests/fixtures/dsh/` (بدون secret).
- [ ] `docs/DSH-CAPABILITIES.md` با سه برچسب: تأییدشده / ردشده / آزمایش‌نشده.
- [ ] CI روی `windows-latest` و `ubuntu-latest`.

### وضعیت پایه

| بند | وضعیت | شاهد/شکاف |
|---|---|---|
| تست/health Windows | ✅ | ۱۸۳ تست و health 9/9 در QA نهایی؛ سند قدیمی ۶۲ تست Linux |
| Integration Audit/Adapter | ✅ | `docs/INTEGRATION-AUDIT-2026-12-09.md`، `agent_adapters.py` |
| قابلیت‌های خام DSH | 🟡 | Audit + raw NDJSON؛ `DSH-CAPABILITIES.md` رسمی وجود ندارد |
| fixtureهای DSH | 🟡 | `artifacts/integration-audit/evidence`؛ `tests/fixtures/dsh` نه |
| CI Windows | ⬜ | `.github/workflows/ci.yml` فقط `ubuntu-latest` |

### Gate فاز ۰

- [ ] هر ادعا فرمان و خروجی متناظر دارد.
- [ ] نسخه/Commit/تاریخ و محدودیت‌ها در سند ثبت شده‌اند.
- [ ] هیچ ادعای «قابل کنترل» بدون آزمون Session نیست.

---

## ۵. چک‌لیست فاز ۱ — ایمنی وضعیت و پروسه‌ها

### طراحی

- [ ] تعریف «آماده برای بررسی» (`watch.enabled` یا معادل) جدا از «فایل تغییر کرد».
- [ ] قفل مشترک پروژه با PID + process start time + lease/heartbeat.
- [ ] مالکیت پروسه: فقط پروسه‌های ثبت‌شده توسط Supervisor.
- [ ] `DSH_HOME` اختصاصی ناظر به‌عنوان پیش‌فرض.

### توسعه

- [ ] `watch` پروژهٔ شروع‌نشده را tick نکند؛ تلاش فقط پس از اعلام پایان کار مصرف شود.
- [ ] قفل مشترک `run` / `loop` / `watch` / `retry` / `reset`.
- [ ] `boot` فقط پروسه‌های owned را متوقف کند؛ kill میزبان خارجی فقط با `--kill-hosts` صریح.
- [ ] `DSH_HOME` اختصاصی در config پیش‌فرض.
- [ ] تست هم‌زمانی `run` + `watch` و تست قفل مرده.

### وضعیت پایه

| بند | وضعیت | شاهد/شکاف |
|---|---|---|
| watch آماده‌بودن | ⬜ | `watch.observe_project` بر اساس fingerprint/status است؛ `watch.enabled` صریح نیست |
| قفل مشترک | ✅ | `locks.py`، تست‌های Phase 1 |
| boot فقط owned | ✅ | `procs.py`، `boot.py`، تست |
| DSH_HOME اختصاصی | ⬜ | `settings.DEFAULTS.executor.dsh_home=""` |
| هم‌زمانی | 🟡 | lock tests؛ سناریوی واقعی run/watch در یک اجرا نه |

### Gate فاز ۱

- [ ] هیچ اجرای هم‌زمان دو نویسنده روی state.
- [ ] هیچ پروسهٔ خارجی کشته نمی‌شود.
- [ ] پروژهٔ دست‌نخورده تلاش/blocked تولید نمی‌کند.

---

## ۶. چک‌لیست فاز ۲ — دروازهٔ کیفیت و آزمون مستقل

### طراحی

- [ ] آزمون پذیرش هر مرحله در `projects/<name>/acceptance/`، بیرون workspace.
- [ ] hash آزمون‌ها قبل/بعد؛ تغییر = شکست امنیتی.
- [ ] اجرای آزمون روی کپی تمیز workspace.
- [ ] مرحلهٔ تولید کد بدون check از نوع `command` نامعتبر.
- [ ] سیاست داور: چک سبز + رد با confidence بالا = `needs_human`، نه pass و نه مصرف attempt.
- [ ] کالیبراسیون qwen3:4b با نمونه‌های درست/غلط و آستانهٔ عددی.

### توسعه

- [ ] `plan.validate`: برای step کدنویسی حداقل یک command check؛ اجرای صفر تست = شکست.
- [ ] انتقال acceptance به بیرون workspace + hash + immutable.
- [ ] اجرای checks روی کپی تمیز.
- [ ] gate جدید `needs_human` و تست آن.
- [ ] مجموعهٔ کالیبراسیون + نرخ false positive/negative و آستانه.
- [ ] fixture باگ `add` (تفریق) و اثبات رد.

### وضعیت پایه

| بند | وضعیت | شاهد/شکاف |
|---|---|---|
| acceptance بیرون workspace | ⬜ | `evidence.run_checks` روی workspace؛ TestOrchestrator isolated اختیاری |
| command check اجباری | ⬜ | `plan.validate` هر check را قبول می‌کند؛ فقط `warnings` هشدار می‌دهد |
| judge fail → needs_human | ⬜ | `gate.decide` در advisor فقط note می‌دهد |
| add bug رد شود | 🟡 | fixture Correction داریم؛ مسیر Runner/acceptance نه |
| کالیبراسیون داور | ⬜ | وجود ندارد |

### Gate فاز ۲

- [ ] نمونهٔ add غلط دیگر commit نمی‌شود.
- [ ] دستکاری آزمون توسط Producer کشف می‌شود.
- [ ] داور به‌تنهایی کار را قبول نمی‌کند.

---

## ۷. چک‌لیست فاز ۳ — DSHAdapter پایدار در Runner

### طراحی

- [ ] رابط واحد `start/resume/send/events/status/close`.
- [ ] `headless` فقط fallback؛ `persistent` پیش‌فرض برای Taskهای تعاملی.
- [ ] Session ID قبل از پایان Turn ذخیره شود.
- [ ] Registry: sessionId, DSH_HOME, workspace, profile, version.

### توسعه

- [ ] `runner` فقط از Adapter استفاده کند؛ انتخاب با `executor.adapter`.
- [ ] ذخیرهٔ فوری session ID حتی در timeout/error.
- [ ] تست قرارداد مشترک برای هر دو Adapter با fixture فاز ۰.
- [ ] دو Turn پشت‌سرهم روی Session واقعی DSH.
- [ ] timeout/خطا شناسه را از بین نبرد.

### وضعیت پایه

| بند | وضعیت | شاهد/شکاف |
|---|---|---|
| Adapter | ✅ | `agent_adapters.py` (`DSHAdapter`, `HeadlessAdapter`) |
| Runner از Adapter | 🟡 | `executor.mode="agent"` اختیاری؛ پیش‌فرض headless |
| Session ID زود ذخیره | 🟡 | Adapter/layer دارد؛ proof timeout نه |
| دو Turn واقعی | ✅ | Integration Audit: turn1/turn2/resume؛ در Runner نه |
| Test قرارداد | 🟡 | `tests/test_agent.py` fake؛ DSH real optional نه |

### Gate فاز ۳

- [ ] Run واقعی DSH: Turn دوم بدون ارسال مجدد، info Turn اول را می‌داند.
- [ ] crash/timeout باعث از دست رفتن Session نمی‌شود.

---

## ۸. چک‌لیست فاز ۴ — رویدادها، صف و بازیابی

### طراحی

- [ ] `state/events.jsonl` (یا مسیر رسمی) با schema نسخه‌دار.
- [ ] صف پایدار: `queued/sent/acknowledged` + idempotency.
- [ ] اگر SDK لغو Turn ندارد، بازخورد پس از پایان Turn.
- [ ] Session Registry کامل و اعتبارسنجی قبل از resume.
- [ ] `running` پس از restart = `interrupted`.
- [ ] توقف اضطراری فقط process tree ثبت‌شده.

### توسعه

- [ ] Event listener و ثبت هر رویداد DSH.
- [ ] صف پیام + تست عدم تحویل تکراری.
- [ ] Session Registry + اعتبارسنجی HOME/workspace/profile/version.
- [ ] تشخیص interrupted و ادامه بدون attempt اضافی.
- [ ] تست kill ناظر وسط Turn و resume.

### وضعیت پایه

| بند | وضعیت | شاهد/شکاف |
|---|---|---|
| Event ledger | 🟡 | `logs/agent-events.jsonl`؛ مسیر/schema سند نه |
| صف idempotent | ✅ | `agent_queue.py` + tests |
| Registry | 🟡 | `agent_session.py`؛ version/profile کامل نه |
| interrupted | 🟡 | Scheduler recovery؛ Runner/Turn کامل نه |
| emergency stop owned | ✅ | `procs.py` |
| kill وسط Turn | ⬜ | تست نشده |

### Gate فاز ۴

- [ ] رویدادها حین اجرا در ledger.
- [ ] پیام حین Turn یک‌بار.
- [ ] kill ناظر → همان مرحله ادامه بدون attempt اضافه.

---

## ۹. چک‌لیست فاز ۵ — چرخهٔ اصلاح واقعی

### طراحی

- [ ] بازخورد ساختاریافته: check، expected/actual، فایل‌های مرتبط، بدون افشای آزمون محرمانه.
- [ ] بازخورد به همان Session.
- [ ] سقف تلاش/زمان/توکن.
- [ ] no-progress: دو خطای یکسان یا diff خالی → needs_human.
- [ ] پروژهٔ `e2e-correction` با نقص عمدی و تکرارپذیر.

### توسعه

- [ ] Revision Request و ارسال از Communication Layer.
- [ ] سقف token در `limits` Runner.
- [ ] تشخیص no-progress و ارجاع به انسان.
- [ ] سه اجرای پیاپی DSH واقعی و ledger هر سه.

### وضعیت پایه

| بند | وضعیت | شاهد/شکاف |
|---|---|---|
| Closed-loop | ✅ | `correction.py` + FakeProducer tests |
| DSH واقعی | ⬜ | فقط SDK messaging audit، نه فیکس واقعی |
| سقف توکن Runner | 🟡 | BudgetManager مستقل؛ Runner نه |
| no-progress → human | ✅ | `tests/test_correction.py` no-progress |
| e2e-correction | ⬜ | پروژه وجود ندارد |
| ۳ اجرای واقعی | ⬜ | انجام نشده |

### Gate فاز ۵

- [ ] نقص کنترل‌شده با DSH واقعی کشف/ارسال/اصلاح/تأیید شود.
- [ ] سقف‌ها رعایت شوند.
- [ ] شکست تکراری → انسان.

---

## ۱۰. چک‌لیست فاز ۶ — دریافت هدف و برنامه‌ریزی

### طراحی

- [ ] فرمان `start`: هدف → Plan + پیش‌نویس acceptance → نمایش → انتظار تأیید.
- [ ] Plan ناقص/unreviewed اجرا نشود.
- [ ] hash پلن تأییدشده ثبت شود.
- [ ] تغییر پلن (شامل followup) تأیید دوباره بخواهد.
- [ ] سه هدف نمونه و گزارش کیفیت.

### توسعه

- [ ] `intake` + `approve` + `plan` یکپارچه.
- [ ] hash پلن در mission/plan.
- [ ] followup steps هم approval را reset کنند.
- [ ] تست: بدون تأیید هیچ Turn اجرایی شروع نشود.
- [ ] سه هدف نمونه.

### وضعیت پایه

| بند | وضعیت | شاهد/شکاف |
|---|---|---|
| intake/approve/plan | ✅ | `intake.py`، CLI |
| plan ناقص اجرا نشود | ✅ | quality gate + approval tests |
| hash پلن | ⬜ | plan version copy؛ hash صریح نه |
| followup reapproval | 🟡 | followup in Runner؛ reset تأیید نه |
| ۳ هدف نمونه | ⬜ | انجام نشده |

### Gate فاز ۶

- [ ] بدون تأیید صریح Goal+Plan هیچ Turn اجرایی شروع نمی‌شود.
- [ ] تغییر پلن نیازمند تأیید دوباره است.

---

## ۱۱. چک‌لیست فاز ۷ — ارکستراسیون آزمون و شواهد

### طراحی

- [ ] check types: unit/lint/e2e/ui (Playwright)/secret-scan؛ timeout و گزارش ماشین‌خوان.
- [ ] خطای زیرساخت آزمون از شکست کار جدا شود؛ attempt مصرف نکند.
- [ ] `state/evidence/<step>/<attempt>/`: diff، output، screenshot، رأی داور، events، hash آزمون.
- [ ] گزارش نهایی از فایل‌ها، نه ادعای مدل.
- [ ] بررسی `mbt/` قبل از ساخت دوباره.

### توسعه

- [ ] TestOrchestrator + profile + selection.
- [ ] Playwright مستقل + screenshot/console/network.
- [ ] Evidence per attempt با hash.
- [ ] جدا کردن infra failure.
- [ ] نقص بصری عمدی → Playwright → بازگشت به Session.

### وضعیت پایه

| بند | وضعیت | شاهد/شکاف |
|---|---|---|
| TestOrchestrator | ✅ | `test_orchestrator.py` + tests |
| Playwright | ✅ | `browser_probe.js` + optional test |
| Evidence per attempt | 🟡 | `test-runs/<run>`؛ `state/evidence/<step>/<attempt>` نه |
| infra failure جدا | 🟡 | `skip`/`error` دارد؛ attempt Runner نه |
| visual defect to Session | ⬜ | integration واقعی نه |

### Gate فاز ۷

- [ ] یک نقص بصری عمدی توسط Playwright کشف و به همان Session برگردانده شود.
- [ ] هر تلاش evidence کامل دارد.

---

## ۱۲. چک‌لیست فاز ۸ — Sandbox، امنیت و Git Gate

### طراحی

- [ ] Allowlist فرمان؛ deny-list فقط لایه دوم.
- [ ] sandbox واقعی: workspace، شبکه، CPU/RAM/time، بدون secret.
- [ ] backend امن پیش‌فرض؛ fallback فقط opt-in صریح.
- [ ] DSH workspace-write behavior آزمایش و مستند شود.
- [ ] Git Gate: approve با diff/evidence؛ publish فقط commit تأییدشده؛ Producer credential انتشار ندارد.

### توسعه

- [ ] env allowlist + scrub secret.
- [ ] sandbox/Job/Docker + deny network.
- [ ] محدودیت process tree tests (۲ پروسه، child).
- [ ] تست فرار از workspace/خواندن کلید/network/publish.
- [ ] ReleaseManager + hash approval.

### وضعیت پایه

| بند | وضعیت | شاهد/شکاف |
|---|---|---|
| Allowlist | ✅ | `security.py` + tests |
| Secret scrub | ✅ | `security.scrub_env` + tests |
| sandbox | 🟡 | Job + proxy-dead + Docker optional؛ fallback بی‌صدا |
| workspace escape test | ⬜ | کامل نیست |
| publish gate | 🟡 | ReleaseManager لاگ/شواهد؛ publish واقعی نه |
| DSH permission test | 🟡 | Integration Audit `workspace-write`؛ escape نه |

### Gate فاز ۸

- [ ] escape/read key/network/publish بدون تأیید همه شکست بخورند.
- [ ] نبود sandbox امن = توقف، نه اجرای ضعیف‌تر.

---

## ۱۳. چک‌لیست فاز ۹ — داشبورد، Telemetry و تأیید انسانی

### طراحی

- [ ] نمایش step/attempt/DSH live events/queue/needs_human/evidence در پنل موجود.
- [ ] اعداد پنل = ledger.
- [ ] تأیید/رد از CLI و پنل با token + Origin/Host + فقط 127.0.0.1.
- [ ] ثبت who/when/commit.
- [ ] بازبینی CORS `proxy.py`.

### توسعه

- [ ] گسترش `ollama_panel.py` و `live.html`، نه پنل جدید.
- [ ] endpointهای صف/رویداد/تأیید.
- [ ] auth token/Origin/Host.
- [ ] audit approval.
- [ ] تست تطابق ledger و رد بدون token.

### وضعیت پایه

| بند | وضعیت | شاهد/شکاف |
|---|---|---|
| پنل موجود | ✅ | `/live` project card/session/tokens |
| step/attempt/queue/events/evidence | ⬜ | نمایش داده نمی‌شود |
| اعداد = ledger | 🟡 | project stats/session؛ ledger کامل نه |
| approval از پنل | ⬜ | فقط CLI |
| token/Origin/Host | ⬜ | none؛ local-only |
| CORS proxy | ⬜ | بازبینی نشده |

### Gate فاز ۹

- [ ] همهٔ وضعیت‌های چرخه در پنل دیده شود.
- [ ] درخواست بدون token رد شود.
- [ ] approval با commit/who/when ثبت شود.

---

## ۱۴. چک‌لیست فاز نهایی — آزمون پذیرش سرتاسری

### طراحی

- [ ] فرمان `acceptance` روی پروژهٔ تازه.
- [ ] تنها دخالت دستی: تأیید Plan و تأیید انتشار.
- [ ] سه اجرای پیاپی روی Windows.
- [ ] `docs/ACCEPTANCE.md` با جدول ۱۱ معیار + مسیر شاهد.
- [ ] هر مورد اثبات‌نشده صریح «رد».

### سناریوی پذیرش

- [ ] هدف → Plan → تأیید Plan.
- [ ] اجرای DSH واقعی + نمایش زنده.
- [ ] تست مستقل.
- [ ] کشف نقص عمدی.
- [ ] ارسال به همان Session.
- [ ] اصلاح.
- [ ] تست دوباره.
- [ ] ثبت evidence.
- [ ] restart ناظر + resume.
- [ ] تلاش publish بدون تأیید → رد.
- [ ] publish آزمایشی با تأیید به remote محلی.

### Gate نهایی

- [ ] هر ۱۱ معیار در یک اجرا.
- [ ] دو شرط اضافه.
- [ ] سه اجرای موفق پیاپی Windows.
- [ ] README/محدودیت‌ها به‌روز.
- [ ] هیچ تست skip/ضعیف/حذف‌شده‌ای برای سبز شدن وجود ندارد.

### وضعیت پایه

| بند | وضعیت |
|---|---|
| فرمان `acceptance` | ⬜ وجود ندارد |
| یک اجرای کامل ۱۱ معیار | ⬜ |
| سه اجرای Windows | ⬜ (183 تست/health داریم، acceptance نه) |
| `docs/ACCEPTANCE.md` | ⬜ |
| publish با remote محلی | ⬜ |

---

## ۱۵. چک‌لیست طراحی داده و قراردادها

### State / Task / Session

- [ ] `project`, `phase`, `step`, `attempt`, `verdict`, `blocked_reason`, `next_action` با schema مشخص.
- [ ] `task_id`, `revision_id`, `session_id`, `correlation_id`, `sequence`, `revision`.
- [ ] وضعیت‌های مجاز و transition matrix.
- [ ] terminal states: `done`, `blocked`, `failed`, `cancelled`, `needs_human`.
- [ ] مهاجرت schema و نسخه.

### Message / Event

- [ ] sender/recipient و typeهای مجاز.
- [ ] ACK و idempotency key.
- [ ] event schema با نسخه و timestamp.
- [ ] retry/backoff/DLQ.
- [ ] payload size و redaction.

### Evidence / Approval

- [ ] evidence path و hash.
- [ ] approval record: who, when, commit hash, plan hash.
- [ ] retention و دسترسی.
- [ ] query برای audit.

---

## ۱۶. چک‌لیست تست و CI

- [ ] Unit: همهٔ state machine/lock/policy/queue.
- [ ] Contract tests: Adapter (fake + real opt-in).
- [ ] Integration: Runner + DSH fake/real.
- [ ] E2E: Playwright + panel.
- [ ] Failure injection: timeout, kill, 500, network, stale session, duplicate.
- [ ] Windows + Linux matrix.
- [ ] CI artifacts: test report, evidence, screenshots.
- [ ] هیچ تستی skip بدون دلیل.
- [ ] کلیدها در CI secret و هرگز log نشوند.

---

## ۱۷. ترتیب اجرا و شاخه‌ها

طبق سند:

1. **فاز ۰** خط مبنا و شناخت DSH.
2. **فاز ۱** ایمنی وضعیت/پروسه.
3. **فاز ۲** دروازهٔ کیفیت و آزمون مستقل.
4. فقط پس از ۱ و ۲: **فاز ۳** Adapter پایدار.
5. **فاز ۴** رویداد/صف/بازیابی.
6. **فاز ۵** اصلاح واقعی.
7. **فاز ۶** Goal/Planning.
8. **فاز ۷** Test Orchestration.
9. **فاز ۸** Sandbox/Security/Git Gate.
10. **فاز ۹** Dashboard/Telemetry/Approval.
11. **فاز نهایی** Acceptance.

### قواعد هر شاخه

- [ ] شاخهٔ `phase-N` از `main`.
- [ ] commit روی `main` ممنوع.
- [ ] push فقط با اجازه.
- [ ] هر رفتار جدید: تست شکست‌خورده → اصلاح → تست سبز.
- [ ] گزارش `docs/PHASE-N.md` با فایل‌ها/فرمان‌ها/شواهد/معیارها.
- [ ] بررسی diff و اجرای independent tests توسط انسان.

---

## ۱۸. Definition of Done

یک فاز «انجام‌شده» است فقط اگر:

- [ ] همهٔ بندهای چک‌لیست فاز تیک خورده یا با دلیل صریح «خارج از دامنه» ثبت شده باشند.
- [ ] تست‌های جدید/قدیمی روی Windows و Linux سبز باشند.
- [ ] خروجی واقعی فرمان‌ها در `docs/PHASE-N.md` ثبت شده باشد.
- [ ] هر معیار پذیرش «قبول / رد / آزمایش‌نشده» با شاهد داشته باشد.
- [ ] هیچ secret/credential در diff/گزارش/test fixture نباشد.
- [ ] هیچ fallback ضعیف‌تری بی‌صدا فعال نشده باشد.
- [ ] پنل/گزارش/ledger با state هم‌خوان باشند.
- [ ] قفل/بازیابی/لغو/تأیید انسان تست شده باشند.
- [ ] Reviewer انسانی diff را دیده و تست‌ها را مستقل اجرا کرده باشد.

---

## ۱۹. شکاف‌های فوری برای شروع اصلاح

اولویت پیشنهادی بر اساس سند و وضعیت پایه:

1. **فاز ۰/۱:** CI Windows + `DSH_HOME` اختصاصی + `watch.enabled` صریح + تست هم‌زمانی.
2. **فاز ۲:** acceptance بیرون workspace + command check اجباری + judge fail → `needs_human` + fixture `add`.
3. **فاز ۳/۴:** Runner روی Adapter persistent + Session Registry + kill/resume.
4. **فاز ۵:** DSH واقعی correction + token cap.
5. **فاز ۶:** plan hash + followup reapproval.
6. **فاز ۷:** evidence per attempt + Playwright→Session.
7. **فاز ۸:** sandbox fail-closed + Git publish gate.
8. **فاز ۹:** پنل صف/رویداد/needs_human/evidence + token.
9. **فاز نهایی:** `acceptance` command + سه اجرای Windows + `docs/ACCEPTANCE.md`.

---

## ۲۰. جمع‌بندی

این چک‌لیست عمداً بین «موجود» و «قابل قبول» فرق می‌گذارد:

- ۱۸۳ تست و health 9/9 نشان می‌دهد هسته سالم است.
- اما معیارهای ۳، ۵، ۶، ۷، ۱۰ و ۱۱ هنوز شاهد end-to-end واقعی ندارند.
- دو شرط پیشنهادی (آزمون غیرقابل‌تغییر + یک نویسنده) باید قبل از ادعای نهایی برقرار شوند.
- ترتیب سند رعایت می‌شود: ابتدا ایمنی/اعتبار «قبول»، سپس اتصال پایدار، سپس چرخهٔ کامل، سپس انتشار.

**هیچ کد production در این مرحله تغییر نکرد؛ این سند فقط چک‌لیست طراحی/توسعه و نقشهٔ اجرای فازها است.**
