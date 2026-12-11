# چک‌لیست دیباگ، توسعه و اصلاح

**مبنا:** گزارش `Report-Assessment.docx` و بازبینی دوم  
**تاریخ:** 2026-12-11  
**Remote baseline:** `main` @ `f4b8a0c`  
**Local review branch:** `fix/review-2` (شامل اصلاحات + مستندات؛ remote نیست)  
**قاعده:** هر تیک فقط با شاهد اجراشده؛ ادعای README یا unit test سبز به‌تنهایی پذیرش نیست.

---

## ۰. وضعیت baseline

- [x] Remote `main` و commit آن ثبت شد: `f4b8a0c`.
- [x] شاخهٔ محلی review مشخص شد و صریحاً «remote-نشده» برچسب خورد.
- [x] ماتریس شواهد ساخته شد: `docs/BASELINE-EVIDENCE-MATRIX.md`.
- [x] گزارش‌های قدیمی به‌عنوان historical/conditional علامت‌گذاری شدند.
- [ ] شاخهٔ `fix/review-2` پس از بازبینی به remote منتقل شود.
- [ ] README/گزارش‌ها با commit منتشرشدهٔ نهایی هم‌تراز شوند.

**گیت:** تا push/merge، هیچ ادعای release بر پایهٔ branch محلی پذیرفته نیست.

---

## ۱. چک‌لیست دیباگ (برای هر خرابی)

### ۱.۱ هویت و محیط

- [ ] commit، branch، Python، Windows/Linux، نسخهٔ DSH و Ollama ثبت شود.
- [ ] project/task/step/attempt/session/revision به هم متصل باشند.
- [ ] `DSH_HOME`، workspace و profile بدانند تازه‌اند یا resume.
- [ ] زمان شروع/پایان و PID فرآیندها ثبت شود.
- [ ] secretها حذف/redact شوند.

### ۱.۲ ورودی و خروجی Runner

- [ ] prompt، command، cwd و env مجاز ثبت شود.
- [ ] stdout/stderr، exit code، timeout و signal ثبت شود.
- [ ] diff/فایل‌های تغییرکرده و scope ثبت شود.
- [ ] خروجی DSH و خطاهای parse نگه داشته شود.

### ۱.۳ JSON-RPC / Session

- [ ] `initialize` و `serverInfo` ثبت شود.
- [ ] `session/query` یا `session/resume` و receipt ثبت شود.
- [ ] `session.status` (running/idle) ثبت شود.
- [ ] `session.event`های turn/step/assistant/tool ثبت شوند.
- [ ] `shutdown`/پایان پروسه ثبت شود.
- [ ] اگر Session جدید ساخته شد، دلیلش مشخص باشد.
- [ ] اگر resume شد، workspace/DSH_HOME/profile سازگار باشند.
- [ ] فقدان cancel به‌عنوان محدودیت ثبت شود، نه pass.

### ۱.۴ Acceptance و Judge

- [ ] hash تعریف acceptance قبل/بعد ثبت شود.
- [ ] hash تست‌های بیرونی seal شود.
- [ ] اجرای acceptance روی کپی تمیز ثبت شود.
- [ ] تست دستکاری‌شده/workspace test نادیده گرفته شود.
- [ ] شکست ماشینی از رد داور جدا ثبت شود.
- [ ] judge unavailable به `unreviewed` برود، نه pass.
- [ ] judge fail با confidence بالا به `needs_human` برود.

### ۱.۵ State و commit

- [ ] هر transition با status/reason/event ثبت شود.
- [ ] `phase=done` فقط با همهٔ steps passed.
- [ ] commit فقط بعد از pass معتبر.
- [ ] شکست commit باعث pass نشود.
- [x] پس از crash، `running` قدیمی به evidence/retry تبدیل شود، نه pass.
- [ ] retry تکراری/غیر idempotent بررسی شود.

### ۱.۶ Lock / Process

- [ ] lock owner، PID، start time و heartbeat بررسی شود.
- [ ] قفل مرده با قفل فعال اشتباه نشود.
- [ ] فقط processهای owned متوقف شوند.
- [ ] process tree/timeout ثبت شود.

### ۱.۷ UI/API

- [ ] `/api/projects` و `/api/live` خروجی 200 و schema درست.
- [x] `POST /api/approve` بدون token → 401.
- [ ] Origin/Host غیر loopback → رد.
- [ ] پنل با ledger هم‌خوان باشد.
- [x] شمارندهٔ صف واقعی باشد (control.queue_pending).

---

## ۲. چک‌لیست توسعه/اصلاح — P0

### P0-1 — دروازهٔ پذیرش مستقل

- [x] acceptance بیرون workspace.
- [x] hash تعریف acceptance.
- [x] hash آزمون‌های بیرونی + seal.
- [x] اجرا روی کپی تمیز.
- [x] تست تغییر workspace test.
- [x] fixture خراب/رد.
- [ ] manifest واحد evidence با hash قبل/بعد در همهٔ مسیرها.
- [ ] اجرای acceptance روی checkout عمومی (نه فقط temp).

**شاهد:** `tests/test_review2.py`, `tests/test_acceptance.py`; `docs/STATE-MACHINE.md`.

### P0-2 — State/Corection

- [x] بازخورد check در `reason/gaps` حفظ می‌شود.
- [x] Corrector از Store مشترک استفاده می‌کند.
- [x] judge/commit callback در correction.
- [x] `phase=done` فقط با همهٔ steps passed.
- [x] crash `running` با evidence → unreviewed/re-review.
- [x] crash `running` بدون evidence → failed/retry.
- [x] crash پس از checks pass و قبل از commit (recovery کاربری CLI).
- [ ] idempotency retry با duplicate command.
- [x] state transition validator برای from→toهای غیرمجاز (StateTransitionError).

**شاهد:** `tests/test_review2.py::test_interrupted_step_with_evidence_is_re_reviewed`; `docs/STATE-MACHINE.md`.

---

## ۳. چک‌لیست توسعه/اصلاح — P1

### P1-1 — Session پایدار

- [x] `agent-session.txt` به Adapter می‌رسد.
- [x] Session موجود `session/resume` می‌شود.
- [x] `dsh_command` رعایت می‌شود.
- [x] resume validation برای workspace/DSH_HOME/profile.
- [x] دو Turn/مرحله واقعی روی یک Session در Runner (`two-step-session-result.json`).
- [x] timeout/error حفظ Session ID در Runner (session saved after result).

### P1-2 — Secret / Sandbox

- [x] کلید از env چک حذف شد.
- [x] کلید فقط به DSH می‌رسد.
- [x] command check با argv بدون shell.
- [x] `git -C . push` رد می‌شود.
- [x] Docker نبود = fail-closed.
- [x] Job Object child limit.
- [ ] تست Docker escape/network در محیط container.
- [x] token cap exhaustion؛ 	est_token_cap_blocks_next_attempt, 	oken-cap-result.json.

### P1-3 — Windows CI

- [x] matrix در `.github/workflows/ci.yml` (+ `workflow_dispatch`).
- [x] اجرای محلی Windows: 220 تست + `validate` پروژه‌های demo/market-x8.
- [ ] اجرای واقعی Windows job روی GitHub Actions و ثبت URL.
  - Branch run `48687097683`: Ubuntu PASS؛ Windows diagnostic-first با `KeyboardInterrupt` و child exit `0xC000013A` متوقف شد.
- [x] اجرای Linux job: `48687097683` / Ubuntu PASS.
- [ ] تفکیک خطای محیط از خطای محصول؛ Windows CI فعلاً محیطی/ناپایدار است.

---

## ۴. چک‌لیست توسعه — P2

- [x] Queue واقعی پنل؛ شاهد: `artifacts/review2/panel-queue-user-test.json` (HTTP 200، queue=2) و `panel-ui-user-test.json` (Edge UI، «۲ در صف»).
- [ ] Firefox/WebKit.
- [ ] axe-core.
- [ ] baseline بصری تأییدشده.
- [x] پنل: queue واقعی (control.queue_pending).
- [x] token برای read APIها (SUPERVISOR_PANEL_READ_TOKEN؛ HTTP 401/200 تست شد).
- [x] Visual failure → correction issue → Playwright recheck → accepted (closed-loop واقعی؛ `visual-closed-loop.json`).
- [x] approval hash + audit (بدون push خودکار)؛ remote push همچنان انسانی است.
- [ ] acceptance نهایی ۱۱ معیاره + سه Windows.

---

## ۵. چک‌لیست هر تغییر

- [ ] معیار پذیرش قبل از کد نوشته شد.
- [ ] تست شکست‌خورده اول نوشته شد.
- [ ] مسیر موفق/خطا/timeout/crash دیده شد.
- [ ] تست منفی نشان می‌دهد gate می‌تواند رد کند.
- [ ] acceptance از write عامل دور است.
- [ ] hash/evidence ثبت شد.
- [ ] run/loop/correct/retry/release سازگارند.
- [ ] Session identity صریح است.
- [ ] secret در log/evidence نیست.
- [ ] commandها argv امن هستند.
- [ ] regression test اضافه شد.
- [ ] Windows CI مشخص است.
- [ ] release فقط با quality gate + تأیید انسان.
- [ ] README و گزارش با واقعیت همان commit هم‌خوان‌اند.

---

## ۶. فرمان‌های شاهد

```powershell
python -m unittest discover -s tests -v
python -m unittest tests.test_review2 -v
python -m supervisor health --model qwen3:4b
python -m supervisor mark-ready --project <name>
python -m supervisor release --project <name> --commit "..." --step <id> --task <t> --revision <r>
python -m supervisor release --project <name> --approve-hash <sha>
```

## ۷. اولویت فوری بعدی

1. Windows CI واقعی.
2. crash پس از pass/pre-commit (end-to-end).
3. acceptance نهایی ۱۱ معیاره روی پروژهٔ تازه.
4. Firefox/WebKit/axe/baseline.
5. Docker escape/network test.
6. acceptance نهایی و سه Windows.

**وضعیت فعلی:** P0 تقریباً بسته؛ P1 نیمه‌باز؛ P2 تا حدی بسته (queue واقعی)؛ acceptance نهایی باز.
