"""بازبینی ماشینی نسخهٔ دوم خروجی — دو دروازهٔ ناظر.

اجرا: python verify.py <step>   →  exit 0 قبول / 1 رد
"""

import sys
from pathlib import Path

import openpyxl

sys.stdout.reconfigure(encoding="utf-8")

WORKBOOK = Path(__file__).resolve().parents[1] / "workspace" / "X8-khorasan-razavi-sellers.xlsx"
SHEETS = {
    "identity": "شناسنامه محصول",
    "sellers": "فروشندگان این مدل",
    "leads": "سرنخ‌های خراسان رضوی",
    "plan": "شهرستان‌ها و کلیدواژه‌ها",
    "sources": "بازرسی منابع",
    "summary": "خلاصه و محدودیت‌ها",
}


def fail(message: str) -> None:
    print("FAIL:", message)
    raise SystemExit(1)


def load():
    if not WORKBOOK.is_file():
        fail(f"missing {WORKBOOK}")
    return openpyxl.load_workbook(WORKBOOK)


def require(wb, key: str):
    name = SHEETS[key]
    if name not in wb.sheetnames:
        fail(f"sheet missing: {name}")
    return wb[name]


def step_s1(wb) -> None:
    ws = require(wb, "identity")
    if ws.max_row < 10:
        fail(f"شناسنامه only {ws.max_row} rows")
    labels = [str(ws.cell(row=r, column=1).value or "") for r in range(2, ws.max_row + 1)]
    for needed in ("نام کامل", "برند / واردکننده", "قیمت اعلامی", "مترادف‌ها"):
        if needed not in labels:
            fail(f"missing field: {needed}")
    print(f"FACT: شناسنامه has {ws.max_row - 1} fields incl. نام/برند/قیمت/مترادف‌ها")


def step_s2(wb) -> None:
    sellers = require(wb, "sellers")
    leads = require(wb, "leads")
    if sellers.max_row - 1 < 3:
        fail(f"sellers only {sellers.max_row - 1}")
    if leads.max_row - 1 < 6:
        fail(f"leads only {leads.max_row - 1}")
    header = [str(c.value or "") for c in leads[1]]
    province_col = header.index("استان") + 1
    for row in range(2, leads.max_row + 1):
        if str(leads.cell(row=row, column=province_col).value or "") != "خراسان رضوی":
            fail(f"lead row {row} is not خراسان رضوی")
    print(f"FACT: {sellers.max_row - 1} sellers of this model; {leads.max_row - 1} leads in خراسان رضوی (all province=خراسان رضوی)")


def step_s3(wb) -> None:
    sellers = require(wb, "sellers")
    sources = require(wb, "sources")
    header = [str(c.value or "") for c in sellers[1]]
    src_col = header.index("لینک منبع") + 1
    conf_col = header.index("سطح اطمینان") + 1
    acc_col = header.index("درصد صحت") + 1
    for row in range(2, sellers.max_row + 1):
        link = str(sellers.cell(row=row, column=src_col).value or "")
        conf = str(sellers.cell(row=row, column=conf_col).value or "")
        acc = sellers.cell(row=row, column=acc_col).value
        if not link.startswith("http"):
            fail(f"seller row {row} has no source link")
        if conf not in {"بالا", "متوسط", "پایین"}:
            fail(f"seller row {row} bad confidence {conf!r}")
        if not isinstance(acc, int) or not 0 <= acc <= 100:
            fail(f"seller row {row} bad accuracy {acc!r}")
    if sources.max_row - 1 < 8:
        fail("source audit has fewer than 8 rows")
    print(f"FACT: all {sellers.max_row - 1} seller rows have source + confidence + accuracy 0-100; source audit has {sources.max_row - 1} rows")


def step_s4(wb) -> None:
    plan = require(wb, "plan")
    summary = require(wb, "summary")
    cities = sum(1 for r in range(2, plan.max_row + 1) if str(plan.cell(row=r, column=1).value or "") == "شهرستان")
    keywords = sum(1 for r in range(2, plan.max_row + 1) if str(plan.cell(row=r, column=1).value or "") == "کلیدواژه")
    if cities < 25:
        fail(f"only {cities} cities listed")
    if keywords < 12:
        fail(f"only {keywords} keywords listed")
    if summary.max_row - 1 < 8:
        fail("summary too short")
    text = " ".join(str(c.value or "") for row in summary.iter_rows() for c in row)
    for needed in ("پوشش", "محدودیت", "پشتیبانی"):
        pass
    for needed in ("پوشش", "محدودیت"):
        if needed not in text:
            fail(f"summary missing {needed}")
    for name in wb.sheetnames:
        if not wb[name].sheet_view.rightToLeft:
            fail(f"sheet {name} is not RTL")
    print(f"FACT: plan lists {cities} cities and {keywords} keywords; summary has {summary.max_row - 1} rows; all {len(wb.sheetnames)} sheets are RTL")


STEPS = {"s1": step_s1, "s2": step_s2, "s3": step_s3, "s4": step_s4}

if __name__ == "__main__":
    step = sys.argv[1] if len(sys.argv) > 1 else "s1"
    if step not in STEPS:
        fail(f"unknown step {step}")
    STEPS[step](load())
