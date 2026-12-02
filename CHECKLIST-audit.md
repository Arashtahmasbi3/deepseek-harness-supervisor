# چک‌لیست اصلاحات ممیزی — انجام شد

| # | یافته | اصلاح | نتیجه |
|---|---|---|---|
| P1-1 | مرحلهٔ بدون چک ماشینی خودکار قبول می‌شود | `validate` خطا می‌دهد + `loop` لیست خالی را رد می‌کند | ✅ تست `test_step_without_checks_is_invalid` |
| P1-2 | شکست commit مانع موفقیت نمی‌شود | `commit_step` → `None`؛ در `loop` و `runner` شکست commit = شکست مرحله | ✅ تست `test_commit_failure_fails_the_step` |
| P1-3 | README به `serve` و لانچرهای حذف‌شده ارجاع دارد | README بازنویسی شد (`boot`/`web`/`web.cmd`) | ✅ |
| P1-4 | README نقش‌ها و run/loop را روشن نمی‌کند | بخش «تفاوت run و loop» و «نقش اولاما» اضافه شد | ✅ |
| P2-1 | advisor با قطع اولاما متوقف می‌شود | در advisor، قطع داور فقط ثبت می‌شود؛ در gate توقف می‌ماند | ✅ تست `test_down_judge_does_not_block` |
| P2-2 | boot فرایندهای بی‌ربط را می‌کشد | pidfile + تأیید marker، فقط همان PID | ✅ |
| P2-3 | مسیر اولاما hard-code است | کشف از `OLLAMA_APP` / مسیر نصب / `ollama serve` | ✅ |
| P2-4 | چک command بی‌قید با shell=True | denylist برای فرمان‌های فاجعه‌بار | ✅ تست `test_dangerous_command_is_blocked` |
| T-1 | تست‌ها در پوشهٔ موقت | `tests/test_supervisor.py` با `tempfile` | ✅ ۵ تست |
| T-2 | نبود CI | `.github/workflows/ci.yml` + `run-tests.cmd` | ✅ |

## نتیجه

- ۵ تست واحد، همه سبز (`python -m unittest discover -s tests -v`)
- نمونه‌ها (`demo`, `market-x8`, `expenses`) اعتبارسنجی می‌شوند
- تاریخچهٔ گیت تمیز: `01ddb09` (نسخهٔ اول) → `9bdab8f` (اصلاحات ممیزی)

## یادداشت (مشکلِ جانبی پیدا و رفع شد)

اجرای تست‌های موقت قبلی، دو کامیت اشتباهی `step s1` را داخل ریپوی ریشه ریخته بود
(چون `reset --yes` پوشهٔ `.git` ورک‌اسپیس را پاک می‌کرد و `git add -A` سراسری،
تغییرات ریشه را commit می‌کرد). تاریخچه با `reset --soft` به دو کامیت تمیز رسید و
push شد. تست‌های جدید با `tempfile` این سناریو را دیگر تولید نمی‌کنند.
