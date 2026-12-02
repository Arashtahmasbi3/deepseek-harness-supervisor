"""Machine check for step 1: does clean_csv actually behave as specified?"""

import os
import sys

sys.path.insert(0, os.getcwd())

import clean  # noqa: E402

SAMPLE = """name,date,note

Ali,1403/05/12, first
Sara,2024-01-05,
   ,   ,
Reza,12/05/2024,third
"""

rows = clean.clean_csv(SAMPLE)

assert isinstance(rows, list), f"expected list, got {type(rows)!r}"
assert len(rows) == 3, f"blank rows not removed correctly: {rows}"
assert rows[0] == {"name": "Ali", "date": "1403-05-12", "note": "first"}, rows[0]
assert rows[1]["date"] == "2024-01-05", rows[1]
assert rows[2]["date"] == "2024-05-12", rows[2]
assert rows[0]["name"] == "Ali", "cells were not trimmed"

print(f"clean_csv ok: {len(rows)} rows kept, dates normalised")
