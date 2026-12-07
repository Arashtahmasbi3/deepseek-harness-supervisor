# نتیجهٔ فاز ۱ — جلوگیری از skip بی‌صدا + نگهبان واقعی

**تاریخ:** ۲۰۲۶-۱۲-۰۷، حدود ۲۳:۳۲ تا ۲۳:۵۵ (Asia/Tehran)  
**وضعیت:** ✅ انجام شد  
**تست‌ها:** ۳۱ تست، همه سبز (`python -m unittest discover -s tests -v`)

---

## ۱. مشکل قبلی

در حالت `advisor`، اگر مدل اولاما نبود:

- `Judge.verdict` خطا برمی‌گرداند،
- `gate.decide` مرحله را **قبول** می‌کرد و فقط یک یادداشت می‌گذاشت،
- `guard` فقط `/api/version` را چک می‌کرد و می‌گفت «برگشت»،
- نتیجه: مرحله بدون بازبینی قبول می‌شد و کسی خبردار نمی‌شد.

---

## ۲. تغییرات

| فایل | تغییر |
|---|---|
| `supervisor/settings.py` | `judge.require_model: true` به پیش‌فرض‌ها اضافه شد |
| `supervisor/preflight.py` | ماژول جدید: `check()` + `write_action()` |
| `supervisor/loop.py` | preflight قبل از هر tick؛ وضعیت `unreviewed`؛ پیام روشن در `NEXT-ACTION.md` |
| `supervisor/runner.py` | preflight قبل از اجرا؛ توقف قبل از executor؛ بازگشایی `unreviewed` بعد از برگشت داور |
| `supervisor/gate.py` | در advisor، خطای داور دیگر «قبول» نمی‌شود (مگر `require_model=false`) |
| `supervisor/guard.py` | چک `/api/tags` + وجود مدل؛ عدم spawn دوباره؛ backoff نمایی |
| `supervisor/planner.py` | پلن بدون بازبینی با `unreviewed=true` ذخیره می‌شود |
| `supervisor/state.py` | وضعیت جدید `unreviewed` + شمارش آن |
| `supervisor/docs.py` / `__main__.py` | برچسب فارسی «بدون بازبینی» |
| `tests/test_supervisor.py` | تست‌های جدید برای preflight/guard/gate/runner |

---

## ۳. رفتار جدید

### ۳٫۱. اگر مدل نباشد

`loop` / `run` / `plan` قبل از هر کار:

1. `judge.ping()` را صدا می‌زنند.
2. اگر مدل نبود:
   - **هیچ تلاشی مصرف نمی‌شود.**
   - مرحله `unreviewed` می‌شود.
   - `NEXT-ACTION.md` با پیام روشن نوشته می‌شود.
   - یک رویداد `preflight` در `logs/ollama-activity.jsonl` ثبت می‌شود (در پنل دیده می‌شود).
3. اگر مدل برگشت، tick بعدی دوباره بررسی می‌کند؛ `run` وضعیت `unreviewed` را به `pending` بازمی‌گرداند.

### ۳٫۲. اگر داور وسط کار قطع شود

- مرحله `unreviewed` می‌شود، نه `passed`.
- commit انجام نمی‌شود.
- `run` با فاز `blocked` متوقف می‌شود.

### ۳٫۳. رفتار قدیمی (اختیاری)

برای پروژه‌هایی که واقعاً می‌خواهند فقط با چک ماشینی جلو بروند:

```json
"judge": {
  "enabled": true,
  "require_model": false
}
```

این تنها راه برگشت به رفتار قبلی است؛ پیش‌فرض امن است.

---

## ۴. نگهبان جدید

```powershell
python -m supervisor guard --once --model qwen3:4b
python -m supervisor guard --interval 60 --model qwen3:4b
```

رفتار:

- `is_up()` اکنون `/api/tags` را می‌خواند، نه فقط `/api/version`.
- اگر API بالا باشد ولی مدل نباشد → «NOT READY»، بدون ری‌استارت.
- اگر پروسهٔ `ollama app.exe`/`ollama.exe` زنده باشد → پروسهٔ دوم spawn نمی‌شود.
- در خطاهای تکراری، فاصلهٔ بررسی نمایی بالا می‌رود (تا ۳۰۰ ثانیه).

نمونهٔ اجرا:

```text
[guard] up and ready
[guard] ollama is up but not ready: model 'no-such-model' missing; installed: qwen3:4b, qwen3:8b
[guard] NOT READY
```

---

## ۵. تست‌ها

```text
Ran 31 tests in 3.766s
OK
```

پوشش جدید:

- preflight با مدل غایب
- mid-tick قطع داور → `unreviewed`
- gate در advisor → عدم قبول در صورت خطای داور
- opt-out با `require_model=false`
- guard: tags/model/عدم restart/عدم spawn
- runner: توقف قبل از executor

**تست یکپارچهٔ واقعی** (با `no-such-model` و لاگ موقت):

```text
blocked_by = judge_unavailable
unreviewed = true
status     = unreviewed
attempts   = 0
NEXT-ACTION.md = ساخته شد
activity   = یک رویداد kind=preflight, verdict=error
```

---

## ۶. کارهای باقی‌مانده

| مورد | فاز |
|---|---|
| token fields (`prompt_eval_count`/`eval_count`) | ۲ |
| telemetry + `/api/live` | ۲ |
| UI `/live` (EEG/ECG/Task Manager) | ۳ |
| کلید DeepSeek در AI Desktop (0.11) | ۰/۴ |
| هشدار/تاریخچه/export | ۴ |

---

## ۷. نکتهٔ عملی

`live-demo` در حال حاضر `done` است؛ برای دیدن preflight روی یک پروژهٔ واقعی، یک پروژهٔ جدید با `goal.md` و `plan` بساز یا یک مرحله را با `retry` بازکن. برای تست سریع:

```powershell
python -m supervisor guard --once --model qwen3:4b
python -m supervisor doctor --project live-demo
```
