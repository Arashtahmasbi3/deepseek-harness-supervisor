"""بازبینی فایل خروجی: شیت‌ها، تعداد ردیف‌ها و نمونه داده."""

import sys
from pathlib import Path

import openpyxl

sys.stdout.reconfigure(encoding="utf-8")

path = Path("projects/market-x8/workspace/X8-khorasan-razavi-sellers.xlsx")
wb = openpyxl.load_workbook(path)
print("file:", path, "| size:", path.stat().st_size, "bytes")
print("sheets:", wb.sheetnames)
for name in wb.sheetnames:
    ws = wb[name]
    print(f"  {name}: {ws.max_row} rows x {ws.max_column} cols | rtl={ws.sheet_view.rightToLeft}")

ws = wb["کانال‌های بالقوه خراسان"]
print("row2:", ws["A2"].value, "|", ws["C2"].value, "|", ws["D2"].value, "|", ws["L2"].value)
ws2 = wb["فروشندگان تأییدشده"]
print("verified row2:", ws2["A2"].value, "|", ws2["J2"].value, "|", ws2["L2"].value)
