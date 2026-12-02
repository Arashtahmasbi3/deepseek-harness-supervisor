"""Demo executor step 1: write clean.py into the workspace."""

from pathlib import Path

SOURCE = '''"""پاک‌سازی CSV: حذف ردیف‌های خالی و استانداردسازی تاریخ."""

from __future__ import annotations

import csv
import io
from datetime import datetime

DATE_FORMATS = ("%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y")


def _to_iso(value: str) -> str:
    text = (value or "").strip()
    if not text:
        return ""
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return text


def clean_csv(text: str) -> list[dict]:
    """Return cleaned rows: no blank rows, trimmed cells, ISO dates."""
    reader = csv.DictReader(io.StringIO(text))
    rows: list[dict] = []
    for raw in reader:
        row = {(key or "").strip(): (value or "").strip() for key, value in raw.items()}
        if not any(row.values()):
            continue
        if "date" in row:
            row["date"] = _to_iso(row["date"])
        rows.append(row)
    return rows


if __name__ == "__main__":
    import sys

    print(clean_csv(sys.stdin.read()))
'''

target = Path.cwd() / "clean.py"
target.write_text(SOURCE, encoding="utf-8")
print("wrote clean.py")
print("clean_csv(text) -> list[dict]; drops blank rows, trims cells, normalises date to YYYY-MM-DD")
