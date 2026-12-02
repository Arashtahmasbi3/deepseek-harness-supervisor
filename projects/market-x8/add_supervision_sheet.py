"""افزودن شیت «گزارش نظارت» از state.json به فایل اکسل."""

import json
import sys
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent
XLSX = ROOT / "workspace" / "X8-khorasan-razavi-sellers.xlsx"
STATE = ROOT / "state" / "state.json"
PLAN = ROOT / "plan.json"

state = json.loads(STATE.read_text(encoding="utf-8"))
plan = json.loads(PLAN.read_text(encoding="utf-8-sig"))
titles = {s["id"]: s["title"] for s in plan["steps"]}

wb = openpyxl.load_workbook(XLSX)
if "گزارش نظارت" in wb.sheetnames:
    del wb["گزارش نظارت"]
ws = wb.create_sheet("گزارش نظارت")

ws.append(["مرحله", "عنوان", "تلاش", "حکم اولاما", "اطمینان", "کامیت", "چک ماشینی", "وضعیت"])
for sid, st in state["steps"].items():
    checks = st.get("checks") or []
    ws.append([
        sid,
        titles.get(sid, ""),
        st.get("attempts", 0),
        st.get("verdict") or "—",
        st.get("confidence"),
        (st.get("commit") or "—"),
        f"{sum(1 for c in checks if c.get('ok'))}/{len(checks)}",
        st.get("status"),
    ])

ws.append([])
ws.append(["شاخص نظارت", "مقدار"])
total = len(state["steps"])
passed = sum(1 for s in state["steps"].values() if s["status"] == "passed")
judged = sum(1 for s in state["steps"].values() if s.get("verdict"))
confidences = [s.get("confidence") for s in state["steps"].values() if isinstance(s.get("confidence"), (int, float))]
ws.append(["مراحل", total])
ws.append(["مراحل قبول‌شده", passed])
ws.append(["مراحلی که داور دید", judged])
ws.append(["میانگین اطمینان داور", round(sum(confidences) / len(confidences), 2) if confidences else 0])
ws.append(["کامیت‌های ثبت‌شده", sum(1 for s in state["steps"].values() if s.get("commit"))])
ws.append([])
ws.append(["تصحیح‌های اعمال‌شده در این دور", ""])
for item in (
    "افزودن ستون «درصد صحت» به هر ردیف (خواستهٔ کاربر)",
    "اصلاح چک‌های فایل‌خوان با encoding='utf-8' در پلن‌ساز",
    "افزودن موجودی workspace به پروندهٔ داور (fix: «فایل وجود ندارد»)",
    "افزودن FACT و قاعدهٔ «VERIFIED FACTS معتبر است» (fix: شمردن اشتباه)",
    "بازپرسی هنگام تناقض pass+gaps در حلقه",
):
    ws.append(["", item])

fill = PatternFill("solid", fgColor="1F4E5A")
for cell in ws[1]:
    cell.fill = fill
    cell.font = Font(bold=True, color="FFFFFF")
    cell.alignment = Alignment(horizontal="center", wrap_text=True)
for row in ws.iter_rows(min_row=2):
    for cell in row:
        cell.alignment = Alignment(vertical="top", wrap_text=True)
ws.freeze_panes = "A2"
ws.sheet_view.rightToLeft = True
widths = [10, 38, 8, 12, 10, 12, 12, 12]
for i, w in enumerate(widths, start=1):
    ws.column_dimensions[get_column_letter(i)].width = w

wb.save(XLSX)
print("supervision sheet added:", XLSX.stat().st_size, "bytes")
print("sheets:", wb.sheetnames)
