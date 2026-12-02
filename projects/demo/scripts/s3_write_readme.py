"""Demo executor step 3: write README.md (thin on attempt 1, complete later)."""

import os
from pathlib import Path

attempt = int(os.environ.get("SUPERVISOR_ATTEMPT", "1"))

MINIMAL = """# CSV cleaner

پاک‌سازی CSV با `clean_csv` از فایل `clean.py`.
"""

FULL = """# CSV cleaner

یک ماژول کوچک پایتون که CSV را پاک‌سازی می‌کند: ردیف‌های خالی را حذف می‌کند،
فاصلهٔ اضافی خانه‌ها را می‌گیرد و ستون `date` را به `YYYY-MM-DD` تبدیل می‌کند.

## استفاده

```python
from clean import clean_csv

rows = clean_csv("name,date,note\\n\\nAli,1403/05/12, first\\nSara,2024-01-05,\\n")
print(rows)
```

خروجی:

```python
[
    {"name": "Ali", "date": "1403-05-12", "note": "first"},
    {"name": "Sara", "date": "2024-01-05", "note": ""},
]
```

## اجرای تست‌ها

```bash
python -m unittest discover -q
```

## محدودیت‌ها

- فقط ستون `date` استاندارد می‌شود؛ بقیهٔ ستون‌ها متن هستند.
- تاریخ‌های شمسی فقط قالب‌شان اصلاح می‌شود و تبدیل تقویمی انجام نمی‌شود.
"""

target = Path.cwd() / "README.md"
if attempt <= 1:
    target.write_text(MINIMAL, encoding="utf-8")
    print("wrote README.md (draft, no example yet)")
else:
    target.write_text(FULL, encoding="utf-8")
    print("wrote README.md with usage example, expected output and test command")

print("CHECKLIST:")
print("- یک فایل CSV نمونه برای تست دستی در مخزن نیست")
