"""بازبینی ماشینی خروجی اکسل — فقط با کتابخانهٔ استاندارد (بدون openpyxl).

با {PY} اجرا می‌شود تا روی هر ماشینی قابل اجرا باشد.
اجرا: python verify.py <step>   →  exit 0 قبول / 1 رد
"""

import re
import sys
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

WORKBOOK = Path(__file__).resolve().parents[1] / "workspace" / "X8-khorasan-razavi-sellers.xlsx"

NS = {
    "m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
}


def fail(message: str) -> None:
    print("FAIL:", message)
    raise SystemExit(1)


class Sheet:
    def __init__(self, name: str, rows: list[list[str]], rtl: bool):
        self.name = name
        self.rows = rows
        self.rtl = rtl


def read_workbook(path: Path) -> list[Sheet]:
    if not path.is_file():
        fail(f"missing {path}")
    sheets: list[Sheet] = []
    with zipfile.ZipFile(path) as zf:
        names = zf.namelist()
        if "xl/sharedStrings.xml" in names:
            root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            shared = ["".join(t.text or "" for t in si.iter(f"{{{NS['m']}}}t")) for si in root.iter(f"{{{NS['m']}}}si")]
        else:
            shared = []
        wb = ET.fromstring(zf.read("xl/workbook.xml"))
        rels = {}
        if "xl/_rels/workbook.xml.rels" in names:
            relroot = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
            for rel in relroot:
                rels[rel.get("Id")] = rel.get("Target", "")
        for sheet_el in wb.iter(f"{{{NS['m']}}}sheet"):
            name = sheet_el.get("name", "")
            target = rels.get(sheet_el.get(f"{{{NS['r']}}}id", ""), "")
            if target.startswith("/"):
                target = target.lstrip("/")
            if not target.startswith("xl/"):
                target = "xl/" + target
            if target not in names:
                continue
            wsroot = ET.fromstring(zf.read(target))
            rtl = False
            for sv in wsroot.iter(f"{{{NS['m']}}}sheetView"):
                if sv.get("rightToLeft") == "1":
                    rtl = True
            grid: dict[str, str] = {}
            for cell in wsroot.iter(f"{{{NS['m']}}}c"):
                ref = cell.get("r", "")
                if not ref:
                    continue
                value = ""
                t = cell.get("t")
                if t == "inlineStr":
                    value = "".join(x.text or "" for x in cell.iter(f"{{{NS['m']}}}t"))
                else:
                    v = cell.find(f"{{{NS['m']}}}v")
                    if v is not None and v.text is not None:
                        value = v.text
                        if t == "s":
                            idx = int(value)
                            value = shared[idx] if idx < len(shared) else ""
                grid[ref] = value
            if grid:
                max_col = 0
                max_row = 0
                for ref in grid:
                    match = re.match(r"([A-Z]+)(\d+)", ref)
                    if not match:
                        continue
                    max_col = max(max_col, _col_idx(match.group(1)))
                    max_row = max(max_row, int(match.group(2)))
            else:
                max_col, max_row = 0, 0
            rows: list[list[str]] = []
            for r in range(1, max_row + 1):
                row = []
                for c in range(max_col + 1):
                    row.append(grid.get(_cell_ref(c, r), ""))
                rows.append(row)
            sheets.append(Sheet(name, rows, rtl))
    return sheets


def _col_idx(letters: str) -> int:
    n = 0
    for ch in letters:
        n = n * 26 + (ord(ch) - ord("A") + 1)
    return n - 1


def _cell_ref(col_idx: int, row: int) -> str:
    col = col_idx + 1
    letters = ""
    while col:
        col, rem = divmod(col - 1, 26)
        letters = chr(ord("A") + rem) + letters
    return f"{letters}{row}"


def _norm(text: str) -> str:
    # strip zero-width chars so ZWNJ/ZWJ spelling never breaks matching
    return (text or "").replace("\u200c", "").replace("\u200d", "")


def by_name(sheets, name):
    wanted = _norm(name)
    for s in sheets:
        if _norm(s.name) == wanted:
            return s
    fail(f"sheet missing: {name}")


def step_s1(sheets) -> None:
    ws = by_name(sheets, "شناسنامه محصول")
    if len(ws.rows) < 10:
        fail(f"شناسنامه only {len(ws.rows)} rows")
    labels = " | ".join(row[0] for row in ws.rows)
    for needed in ("نام کامل", "برند", "قیمت", "مترادف"):
        if needed not in labels:
            fail(f"missing field: {needed}")
    print(f"FACT: شناسنامه has {len(ws.rows)} rows incl. نام/برند/قیمت/مترادف‌ها")


def step_s2(sheets) -> None:
    sellers = by_name(sheets, "فروشندگان این مدل")
    leads = by_name(sheets, "سرنخ‌های خراسان رضوی")
    if len(sellers.rows) - 1 < 3:
        fail(f"sellers only {len(sellers.rows) - 1}")
    if len(leads.rows) - 1 < 6:
        fail(f"leads only {len(leads.rows) - 1}")
    header = [c for c in leads.rows[0]]
    province_col = header.index("استان") if "استان" in header else -1
    if province_col >= 0:
        for row in leads.rows[1:]:
            if row[province_col] != "خراسان رضوی":
                fail("lead row is not خراسان رضوی")
    print(f"FACT: {len(sellers.rows) - 1} sellers; {len(leads.rows) - 1} leads in خراسان رضوی")


def step_s3(sheets) -> None:
    sellers = by_name(sheets, "فروشندگان این مدل")
    sources = by_name(sheets, "بازرسی منابع")
    header = sellers.rows[0]
    src_col = header.index("لینک منبع")
    conf_col = header.index("سطح اطمینان") if "سطح اطمینان" in header else -1
    for row in sellers.rows[1:]:
        if not (src_col < len(row) and row[src_col].startswith("http")):
            fail("seller row has no source link")
        if conf_col >= 0 and row[conf_col] not in {"بالا", "متوسط", "پایین"}:
            fail(f"bad confidence {row[conf_col]!r}")
    if len(sources.rows) - 1 < 8:
        fail("source audit has fewer than 8 rows")
    print(f"FACT: all {len(sellers.rows) - 1} seller rows have source + confidence; audit has {len(sources.rows) - 1} rows")


def step_s4(sheets) -> None:
    plan_sheet = by_name(sheets, "شهرستان‌ها و کلیدواژه‌ها")
    summary = by_name(sheets, "خلاصه و محدودیت‌ها")
    cities = sum(1 for r in plan_sheet.rows[1:] if r and r[0] == "شهرستان")
    keywords = sum(1 for r in plan_sheet.rows[1:] if r and r[0] == "کلیدواژه")
    if cities < 25:
        fail(f"only {cities} cities")
    if keywords < 12:
        fail(f"only {keywords} keywords")
    if len(summary.rows) - 1 < 8:
        fail("summary too short")
    text = " ".join(c for row in summary.rows for c in row)
    for needed in ("پوشش", "محدودیت"):
        if needed not in text:
            fail(f"summary missing {needed}")
    for s in sheets:
        if not s.rtl:
            fail(f"sheet {s.name} is not RTL")
    print(f"FACT: {cities} cities, {keywords} keywords, summary ok, all {len(sheets)} sheets RTL")


STEPS = {"s1": step_s1, "s2": step_s2, "s3": step_s3, "s4": step_s4}

if __name__ == "__main__":
    step = sys.argv[1] if len(sys.argv) > 1 else "s1"
    if step not in STEPS:
        fail(f"unknown step {step}")
    STEPS[step](read_workbook(WORKBOOK))
