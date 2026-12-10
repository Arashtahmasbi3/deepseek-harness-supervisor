# گزارش فاز شش — چرخهٔ خودکار اصلاح و بازبینی

**تاریخ:** ۲۰۲۶-۱۲-۰۹ (Asia/Tehran)  
**وضعیت:** انجام شد؛ یک تست واقعی شکست‌خورده تشخیص داده شد، Revision ساخته شد، به Producer رفت، فیکس دریافت شد، تست‌ها دوباره اجرا شدند و Reviewer مستقل آن را پذیرفت.

---

## ۰. نتیجهٔ کوتاه

```text
buggy calc.py (a - b) + real unittest
        │
        ▼
Verifier: command check FAILED
        │
        ▼
Issue: category=test, severity=high, fingerprint, evidence
        │
        ▼
Revision rev-… → AgentCommunicationLayer → Producer
        │
        ▼
Producer fix: a + b
        │
        ▼
Verifier: test PASSED + diff/scope
        │
        ▼
IndependentReviewer: verdict=pass
        │
        ▼
Revision accepted + state passed
```

---

## ۱. Issue Detection

**`supervisor/issues.py`**

### منابع

- **تست/چک ماشینی:** `evidence.run_checks` → هر check ناموفق یک Issue.
- **اجرای برنامه:** `result_error` → category=`run`.
- **Static analysis:** `correction.static_commands` (اختیاری) → category=`static`.
- **Security testing:** `correction.security_commands` (اختیاری) → category=`security`.
- **Diff/Scope:** فایل‌های تغییرکرده در برابر `step.file_scope` → category=`scope`.

### Issue

```json
{
  "issue_id": "iss-…",
  "category": "test|run|static|security|scope",
  "severity": "low|medium|high|critical",
  "confidence": 0.99,
  "step_id": "s1",
  "task_id": "s1",
  "revision": 1,
  "title": "failed check command",
  "detail": "...",
  "file": "",
  "evidence": {...},
  "fingerprint": "…",
  "status": "open"
}
```

- `fingerprint = sha256(category + step + normalized detail + file)`.
- `IssueStore` (`state/issues.json`) با `occurrences` و `last_seen_at` ادغام می‌کند؛ همان ایراد دوبار ثبت نمی‌شود.
- `resolve()` پس از پذیرش Revision.

### دسته‌بندی و Severity

| منبع | category | severity پیش‌فرض | confidence |
|---|---|---|---|
| check ناموفق | test/static | high | 0.99 |
| executor error | run | high | 0.95 |
| scope | scope | medium | 0.85 |
| security command | security | high | 0.9 |
| static command | static | medium | 0.9 |

---

## ۲. Revision Request

**`supervisor/revision.py`**

مدل مستقل:

```json
{
  "revision_id": "rev-…",
  "project": "bug",
  "step_id": "s1",
  "task_id": "s1-rev1",
  "issue_ids": ["iss-…"],
  "attempt": 1,
  "parent_revision": "",
  "acceptance_violated": ["add(2,3) == 5"],
  "expected_change": "Fix the failing checks at the root cause.",
  "allowed_scope": ["calc.py"],
  "required_tests": ["unit"],
  "status": "requested|in_progress|delivered|rejected|accepted|failed",
  "session_id": "session-…",
  "before": {...},
  "after": {...},
  "review": {...},
  "result": {...},
  "created_at": "…",
  "updated_at": "…"
}
```

- `state/revisions.json` تاریخچهٔ همهٔ Revisionها.
- `parent_revision` ارتباط با نسخهٔ قبلی.
- `format_request` متن تحویل به Producer شامل:
  - Issueها و شواهد
  - معیار پذیرش نقض‌شده
  - تغییر مورد انتظار
  - محدودهٔ مجاز فایل
  - تست‌های لازم
  - Revision قبلی (برای جلوگیری از تکرار)
  - ممنوعیت تغییر خارج از scope

---

## ۳. تحویل به Producer

`ClosedLoopCorrector._producer`:

- انتخاب Producer از `AgentCommunicationLayer` (DSH SDK یا fallback).
- اگر Session فعال باشد: `send_message`؛ در غیر این صورت `dispatch` با
  `mission/task/session` جدید.
- صف SQLite پیام را با ACK/Correlation ثبت می‌کند.
- نتیجه/رویدادها/Usage/Error در Revision ذخیره می‌شود.
- Timeout/Error → Revision `failed`؛ چرخه متوقف/تکرار نمی‌شود.

---

## ۴. بازبینی مستقل

**`supervisor/correction.py`**

`Verifier`:

- اجرای مجدد همهٔ checkهای مرحله (شامل تست شکست‌خورده).
- `regression_commands` (اختیاری) برای Regression.
- `required_tests` در Revision ثبت می‌شوند.
- `changed_files` + `diff_stat` + مقایسه با `file_scope`.
- خروجی ساختاریافته:
  ```json
  {"checks": [...], "files": [...], "diff": "...",
   "scope_ok": true, "outside_scope": [], "regression": [...]}
  ```

`IndependentReviewer`:

- جدا از Producer و بر اساس شواهد ماشینی:
  - check ناموفق → fail
  - regression ناموفق → fail
  - خارج از scope → fail
  - issue باز → fail
  - در غیر این صورت pass
- خروجی: `{verdict, confidence, reason, gaps}`.
- Reviewer قابل تزریق است (می‌توان مدل مستقل/داور دیگر داد).

---

## ۵. عدم پیشرفت و راهبرد

`ClosedLoopCorrector.run`:

- `no_progress` وقتی:
  - Producer پاسخ `ok=false` بدهد، یا
  - diff تکراری/بی‌تغییر باشد، یا
  - مجموعهٔ fingerprintها همان بماند و فایلی تغییر نکند، یا
  - تعداد Issueها افزایش یابد.
- دو شکست متوالی با عدم پیشرفت → **Escalation**.
- پس از دو تلاش، در صورت وجود Producer دیگر، **تغییر Producer** پیشنهاد/اعمال می‌شود.
- `ESCALATION.md` شامل Revisionها، شواهد و دلیل.
- سقف `max_attempts` → توقف و ارجاع به انسان.

---

## ۶. آزمون واقعی (باگ + فیکس)

Fixture:

```python
# calc.py (bug)
def add(a, b):
    return a - b

# test_calc.py
self.assertEqual(add(2, 3), 5)
```

۱. `Verifier` → command check FAILED (`-1 != 5`).
۲. `Issue` با severity=high ساخته و dedupe شد.
۳. `Revision` ساخته شد و به FakeProducer (جایگزین Producer؛ همان contract) تحویل شد.
۴. Producer فایل را به `a + b` اصلاح کرد.
۵. `Verifier` → PASSED؛ diff/scope درست.
۶. `IndependentReviewer` → verdict=pass.
۷. Revision `accepted`؛ state مرحله `passed`.

تست‌های واقعی:

```text
tests/test_correction.py (۶ تست)
  real failure detection + dedupe
  scope issue
  real bug fixed + accepted
  no-progress → escalation
  reviewer rejection → new revision
  scope violation → escalation
```

```text
Ran 159 tests in 26.8s
OK
```

Health: ۹/۹ `OK` — DSH ۸٫۰۳s، داوری ۱٫۲۷s، پنل ۰٫۱۴s.

۱۱ تست فاز ۴ + ۱۵ تست فاز ۵ + ۶ تست فاز ۶ + ۱۲۷ تست قبلی = **۱۵۹**.

---

## ۷. CLI

```powershell
python -m supervisor correct --project bug --step s1 --max-attempts 3
python -m supervisor issues --project bug
python -m supervisor revisions --project bug --step s1
```

- `correct` بدون `--step` اولین مرحلهٔ failed/blocked را انتخاب می‌کند.
- `--producer`/`--session` برای انتخاب/ادامهٔ Producer.
- خروجی ۰ = accepted، ۲ = escalated/failed.

برای فعال‌سازی در `Supervisor.run`:

```json
"correction": {
  "enabled": true,
  "max_attempts": 3,
  "timeout_s": 300,
  "regression_commands": [],
  "static_commands": [],
  "security_commands": []
}
```

در `executor.mode="agent"`، `Supervisor` از همان Communication Layer استفاده می‌کند.

---

## ۸. انطباق با چک‌لیست

### ۶٫۱

| بند | وضعیت |
|---|---|
| خطاهای تست | ✅ checks |
| خطاهای اجرا | ✅ executor error |
| Static Analysis | ✅ `static_commands` |
| Security Testing | ✅ `security_commands` |
| بررسی Diff/Scope | ✅ |
| اتصال خطا به Task/Revision | ✅ step/task/revision |
| دسته‌بندی | ✅ category |
| Severity/Confidence | ✅ |
| Evidence | ✅ JSON |
| تشخیص تکراری | ✅ fingerprint/occurrences |

### ۶٫۲

| بند | وضعیت |
|---|---|
| مدل Revision مستقل | ✅ `Revision` |
| مشکل/شواهد | ✅ |
| معیار پذیرش نقض‌شده | ✅ |
| تغییر مورد انتظار | ✅ |
| محدودهٔ مجاز | ✅ |
| تست‌های لازم | ✅ |
| تعداد تلاش | ✅ attempt |
| ارتباط با نسخهٔ قبلی | ✅ parent_revision |

### ۶٫۳

| بند | وضعیت |
|---|---|
| ارسال از Communication Layer | ✅ |
| ACK | ✅ |
| پیگیری اجرا | ✅ session/status/result |
| Diff جدید | ✅ Verifier |
| نتیجه/Evidence جدید | ✅ Revision after/evidence |
| عدم پاسخ Producer | ✅ error/timeout |
| Timeout/Recovery | ✅ config/timeout و resume |

### ۶٫۴

| بند | وضعیت |
|---|---|
| اجرای مجدد تست شکست‌خورده | ✅ |
| Regression | ✅ `regression_commands` |
| تست‌های مرتبط | ✅ required_tests |
| Diff جدید | ✅ |
| Scope | ✅ |
| Reviewer مستقل | ✅ `IndependentReviewer` |
| Verdict ساختاریافته | ✅ |
| پذیرش/رد | ✅ |
| Revision جدید در شکست | ✅ |
| سقف تلاش | ✅ max_attempts |
| ارجاع به انسان | ✅ ESCALATION.md |

### ۶٫۵

| بند | وضعیت |
|---|---|
| مقایسه Revisionهای متوالی | ✅ history |
| تشخیص راهکار تکراری | ✅ diff hash/fingerprint |
| افزایش خطاها | ✅ count |
| تغییر خارج از scope | ✅ |
| چرخهٔ بی‌پایان | ✅ max/no-progress |
| تغییر راهبرد | ✅ prompt + producer switch |
| ارجاع به Producer دیگر | ✅ registry alternatives |
| درخواست تصمیم کاربر | ✅ escalation |

### معیار پذیرش

✅ باگ واقعی → تشخیص → Revision → Producer → فیکس → تست مجدد → Reviewer → پذیرش/ارجاع.

---

## ۹. محدودیت‌ها

1. تست‌های واحد از **FakeProducer** برای فیکس قطعی استفاده می‌کنند؛ خود DSH SDK در فاز ۵ واقعی تست شد. برای فیکس LLM واقعی، `correct` با `--producer dsh` اجرا شود.
2. Static/Security فقط اگر command در config تعریف شود اجرا می‌شوند (ابزار پیش‌فرض تحمیل نمی‌شود).
3. `IndependentReviewer` پیش‌فرض deterministic است؛ Reviewer مدل مستقل قابل تزریق است ولی به‌صورت پیش‌فرض برای سرعت/هزینه اجرا نمی‌شود.
4. `Supervisor` فقط وقتی `correction.enabled=true` باشد چرخه را خودکار صدا می‌زند؛ CLI `correct` مستقل است.
5. فیکس Producer روی workspace می‌نویسد؛ محدودهٔ scope بررسی می‌شود اما rollback خودکار در صورت خرابی کامل وجود ندارد (escalation می‌شود).
6. `ESCALATION.md` یک artifact محلی است؛ اعلان بیرونی (ایمیل/Slack) ندارد.

---

## ۱۰. فایل‌ها

| فایل | نقش |
|---|---|
| `supervisor/issues.py` | Issue model، detection، dedupe، store |
| `supervisor/revision.py` | Revision model/store/request prompt |
| `supervisor/correction.py` | Verifier، Reviewer، ClosedLoopCorrector |
| `supervisor/runner.py` | قلاب `correction.enabled` |
| `supervisor/__main__.py` | `correct`، `issues`، `revisions` |
| `tests/test_correction.py` | ۶ تست واقعی |
| `state/issues.json` / `state/revisions.json` | شواهد runtime |

---

## ۱۱. جمع‌بندی

فاز شش Supervisor را از گزارشگر به **مدیر چرخهٔ اصلاح** تبدیل کرد:
خطا را می‌بیند، شواهد و Severity می‌سازد، Revision مستقل با scope/tests/acceptance
می‌نویسد، آن را از Communication Layer به Producer می‌دهد، پاسخ/ACK را ثبت می‌کند،
تست و Regression و diff/scope را دوباره می‌سنجد، Reviewer مستقل verdict می‌دهد و
در صورت عدم پیشرفت متوقف و به انسان ارجاع می‌دهد.
