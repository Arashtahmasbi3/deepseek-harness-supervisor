# گزارش فاز چهار — Goal Intake و Planning Engine

**تاریخ:** ۲۰۲۶-۱۲-۰۹ (Asia/Tehran)  
**وضعیت:** انجام شد؛ از یک هدف طبیعی تا Goal/Plan قابل تأیید، با دروازهٔ اجرا و نسخه‌بندی.

---

## ۰. جریان جدید

```text
"یک ابزار جمع دو عدد بساز؛ بدون کتابخانه خارجی؛ تست داشته باشد."
        │
        ▼
   intake (متن خام + mission id + تحلیل + سؤال)
        │
        ▼
   goal.md v1 ──► approve --goal ──► goal approved
        │
        ▼
   plan (DeepSeek + داور) ──► plan.json draft + plan v1
        │
        ▼
   approve --plan ──► plan approved
        │
        ▼
   run / loop / scheduler ──► فقط اکنون اجازهٔ اجرا
```

هیچ‌کدام از `Supervisor.run`، `loop.tick` و `scheduler.enqueue` پیش از تأیید
Goal و Plan کد اجرا نمی‌کنند. پروژه‌های قدیمی که `mission.json` ندارند، مثل قبل
با `goal.md`/`plan.json` دستی کار می‌کنند (سازگاری عقب‌رو).

---

## ۱. Goal Intake

**`supervisor/intake.py` (جدید)**

### ۱٫۱. دستور طبیعی

```powershell
python -m supervisor intake --text "یک ابزار جمع دو عدد بساز؛ بدون کتابخانه خارجی؛ تست داشته باشد."
# یا از stdin:
"..." | python -m supervisor intake
```

- متن خام در `projects/<name>/state/raw-goal.txt` ذخیره می‌شود.
- شناسهٔ مأموریت: `m-YYYYmmdd-HHMMSS-xxxxxx`.
- اگر `--project` ندهی، پروژه از کلمات لاتین متن یا `mission-xxxxxx` ساخته می‌شود.
- خروجی خلاصهٔ JSON + مسیر `goal.md` + سؤال‌های تکمیلی.

### ۱٫۲. استخراج

دو مسیر:

1. **heuristic پیش‌فرض** (بدون هزینه/شبکه): sentence/clause splitting،
   کلیدواژه‌های محدودیت (`بدون`, `فقط`, `حداکثر`, `آفلاین`, …)،
   معیار پذیرش، واژه‌های مبهم (`بهتر`, `سریع`, `دقیق`, `ساده`, …) و
   تناقض‌های رایج (`بدون تست` ↔ `تست کامل`, `آفلاین` ↔ `API`, …).
2. **`--llm` اختیاری**: از DeepSeek برای استخراج JSON با همان فیلدها؛
   در خطا به heuristic برمی‌گردد.

فیلدها: `title`, `objective`, `requirements`, `constraints`, `non_goals`,
`acceptance`, `questions`, `ambiguities`, `contradictions`.

اگر تناقض یا سؤال باقی باشد، وضعیت `needs_clarification` است. کاربر می‌تواند
با `--answer` پاسخ بدهد؛ نسخهٔ جدید Goal ساخته می‌شود.

### ۱٫۳. نسخه‌ها و تاریخچه

- `state/versions/goal-v1.md`، `goal-v2.md`، …
- `state/mission.json` (current + version list + approval)
- `state/mission-history.jsonl` (created/answered/goal_approved/plan_registered/plan_approved)
- هر تغییر Goal نسخهٔ قبلی را نگه می‌دارد، `goal_approved` را false و
  `current_plan_version` را صفر می‌کند؛ یعنی Plan قبلی دیگر قابل اجرا نیست.

### ۱٫۴. تأیید

```powershell
python -m supervisor approve --project <name> --goal
python -m supervisor approve --project <name> --plan
```

- فقط نسخهٔ جاری قابل تأیید است.
- `approve --goal` تأیید Plan قبلی را باطل می‌کند.
- بدون هر دو تأیید، `intake.gate()` دلیل block را برمی‌گرداند.

---

## ۲. Planning Engine

### ۲٫۱. ساختار Plan

`plan.json` علاوه بر فاز/مرحله/چک، اکنون دارد:

| فیلد | معنی |
|---|---|
| `depends_on` | وابستگی بین Taskها |
| `file_scope` | محدودهٔ فایل‌های مجاز (workspace-relative) |
| `required_tests` | تست‌های الزامی |
| `risk` | `low/medium/high` |
| `parallelizable` | امکان اجرای موازی |
| `covers` | پوشش خواسته‌های Goal (`R1`, `R2`, …) |
| `estimate` | تخمین `minutes`/`tokens` |
| `budget` | جمع تخمین پلن |
| `parallel_groups` | گروه‌های بدون وابستگی قابل موازی |
| `mission_id` | اتصال به Goal/تأیید |

`planner.PLANNER_SYSTEM` این فیلدها را الزام می‌کند و `normalise` آن‌ها را
حفظ می‌کند.

### ۲٫۲. دروازهٔ کامل بودن Plan

`plan.validate`/`planner._assert_writable`:

- هیچ Task بدون `acceptance` پذیرفته نمی‌شود.
- هیچ Task بدون `checks` (روش اثبات) پذیرفته نمی‌شود.
- `required_tests` بدون command check رد می‌شود.
- وابستگی دوری و وابستگی به Task ناشناس رد می‌شود.
- Task بزرگ: instruction > 800 کاراکتر، acceptance > 4، checks > 6 → رد
  با پیام «split it».
- Task تکراری: title+instruction نرمال‌شده یکسان → رد.
- `file_scope` مطلق یا `..` → رد.
- `covers` باید همهٔ `R*`های Goal را پوشش دهد (برای mission).
- محدودیت‌های Goal: اگر «بدون وابستگی/آفلاین» باشد و command check شامل
  `pip install`/`npm install`/`curl`/`wget` باشد → رد.
- پوشش جنبه‌ها (`functional`, `tests`, `security`, …) مثل قبل الزامی است.

پلن ناقص هرگز `plan.json` را بازنویسی نمی‌کند.

### ۲٫۳. نسخه و تأیید Plan

`cmd_plan` بعد از ساخت موفق:

- `intake.register_plan(project, plan)` → `state/versions/plan-vN.json` و
  `mission.plan_versions`.
- `plan_approved=False`؛ چاپ راهنمای `approve --plan`.
- اجرای مجدد `plan` نسخهٔ جدید می‌سازد و تأیید قبلی را باطل می‌کند.

---

## ۳. دروازهٔ اجرا

| مسیر | بررسی |
|---|---|
| `Supervisor.run` | `intake.gate` قبل از هر step؛ phase=`blocked` |
| `loop.tick` | قبل از خواندن current step؛ `blocked_by=approval` |
| `scheduler.enqueue` | mission تأییدنشده را با `ValueError` رد می‌کند |
| `plan` | بدون `goal_approved` اجرا نمی‌شود |
| پروژهٔ بدون mission | رفتار قدیمی (سازگاری) |

---

## ۴. تست‌ها

`tests/test_intake.py` (۱۱ تست):

- ساخت mission از متن طبیعی، raw file، `goal.md` با `R1`، version 1.
- تناقض → `needs_clarification` + سؤال.
- `--answer` → goal v2، ابطال approval، حفظ history.
- analyzer تزریقی.
- Plan quality: بدون acceptance/checks، cycle، duplicate، oversized،
  `file_scope` فرار، پوشش ناقص `R1` → رد.
- دروازهٔ اجرا: Goal تأییدنشده → phase=blocked؛ پس از Goal+Plan approval
  با script executor → phase=done.

نتیجهٔ کل:

```text
$ python -m unittest discover -s tests -q
Ran 138 tests in 19.8s
OK
```

تفکیک: ۱۲۷ تست فازهای قبل + ۱۱ تست Goal/Plan = **۱۳۸**.

Smoke واقعی CLI:

```text
python -m supervisor intake --project intake-smoke --text "..."
  mission m-...
  status goal_draft / needs_clarification
  goal.md ساخته شد
python -m supervisor approve --project intake-smoke --goal
  [approve] goal v1 تأیید شد.
```

Health (بدون تغییر منطق اجرا):

```text
[OK] dsh_executor      11.23s
[OK] ollama_verdict    1.30s
[OK] panel_live        0.12s
نتیجه: سالم
```

---

## ۵. انطباق با چک‌لیست فاز چهار

### ۴٫۱. Goal Intake

| بند | وضعیت |
|---|---|
| دریافت دستور طبیعی | ✅ `intake --text`/stdin |
| ذخیرهٔ متن خام | ✅ `state/raw-goal.txt` |
| شناسهٔ مأموریت | ✅ `m-…` |
| تشخیص هدف/محدودیت/خواسته | ✅ heuristic + LLM اختیاری |
| تشخیص ابهام/تناقض | ✅ questions/ambiguities/contradictions |
| سؤال تکمیلی | ✅ `needs_clarification` + `--answer` |
| `goal.md` اولیه | ✅ |
| نسخه/تاریخچه | ✅ `goal-vN.md` + `mission-history.jsonl` |
| ارائه برای تأیید | ✅ `approve --goal` |
| جلوگیری از اجرا قبل از تأیید | ✅ runner/loop/scheduler |

### ۴٫۲. Planning Engine

| بند | وضعیت |
|---|---|
| Goal → اهداف فرعی | ✅ phases/outcome |
| اهداف فرعی → Taskهای مستقل | ✅ steps |
| وابستگی Taskها | ✅ `depends_on` |
| امکان اجرای موازی | ✅ `parallelizable`/`parallel_groups` |
| Acceptance Criteria | ✅ الزامی |
| محدودهٔ فایل | ✅ `file_scope` + validation |
| تست‌های الزامی | ✅ `required_tests` + command check |
| ریسک | ✅ `risk` |
| تخمین منابع/بودجه | ✅ `estimate`/`budget` |
| بررسی کامل بودن | ✅ quality gate |
| نسخه‌های Plan | ✅ `plan-vN.json` |
| ارائه برای تأیید | ✅ `approve --plan` |

### ۴٫۳. جلوگیری از Plan ناقص

| بند | وضعیت |
|---|---|
| بدون معیار پذیرش | ✅ رد |
| بدون روش اثبات | ✅ checks الزامی |
| وابستگی دوری | ✅ رد |
| Task بیش از حد بزرگ | ✅ رد + پیام split |
| Task تکراری | ✅ رد |
| پوشش اهداف کلان | ✅ aspects + `covers R*` |
| سازگاری با محدودیت‌ها | ✅ heuristic constraint check |

### معیار پذیرش

- فقط یک هدف طبیعی وارد می‌شود: ✅ CLI/instdin.
- سیستم Goal و Plan قابل تأیید می‌سازد: ✅.
- خودسرانه وارد تغییر کد نمی‌شود: ✅ گیت در سه مسیر اجرا.

---

## ۶. محدودیت‌ها

1. استخراج heuristic است؛ `--llm` کیفیت بیشتری می‌دهد ولی وابسته به شبکه است.
2. Plan هنوز با DeepSeek/Ollama ساخته می‌شود؛ در محیط بدون مدل، `plan` متوقف
   می‌شود (طبق preflight).
3. «Task بزرگ» فعلاً **رد** می‌شود و به کاربر می‌گوید split کند؛ تقسیم خودکار
   معنایی انجام نمی‌شود.
4. `parallelizable` در سطح Plan ثبت می‌شود؛ اجرای موازی **درون یک پروژه**
   هنوز انجام نمی‌شود (Scheduler موازی بین پروژه‌هاست).
5. دروازه فقط برای missionهای جدید فعال است؛ پروژه‌های قدیمی بدون mission
   سازگاری عقب‌رو دارند.
6. تأیید از CLI انجام می‌شود (بدون UI تأیید در پنل).

---

## ۷. فایل‌ها

| فایل | تغییر |
|---|---|
| `supervisor/intake.py` | جدید: intake/analyze/versions/gate/approve |
| `supervisor/planner.py` | فیلدهای جدید Plan + quality gate + budget |
| `supervisor/plan.py` | Step fields + duplicate/oversize/scope/required_tests |
| `supervisor/__main__.py` | `intake`، `approve`، gate در `plan` |
| `supervisor/runner.py` | gate قبل از اجرا |
| `supervisor/loop.py` | gate قبل از current step |
| `supervisor/scheduler.py` | gate در `enqueue` |
| `tests/test_intake.py` | ۱۱ تست |
| `README.md` | مسیر Goal→Approval→Plan |

---

## ۸. جمع‌بندی

فاز چهار نقطهٔ شروع را هوشمند کرد: دستور طبیعی → mission و Goal نسخه‌دار →
سؤال/تأیید → Plan با وابستگی، پذیرش، تست، ریسک، بودجه و محدودهٔ فایل →
تأیید صریح. دروازهٔ اجرا در `run`، `loop` و `scheduler` تضمین می‌کند تا
تأیید کاربر هیچ کدی تغییر نکند. ۱۳۸ تست و health سرتاسری سبز است.
