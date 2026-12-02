"""Demo executor step 2: write test_clean.py.

Attempt 1 deliberately produces a broken import so the machine gate rejects it,
which demonstrates a real retry loop instead of a rubber-stamped pass.
"""

from pathlib import Path

import os

attempt = int(os.environ.get("SUPERVISOR_ATTEMPT", "1"))

BROKEN = '''import unittest

from clean import clean_csv, clean_rows


class TestClean(unittest.TestCase):
    def test_blank_rows_removed(self):
        self.assertEqual(len(clean_rows("a,b\\n\\n")), 0)


if __name__ == "__main__":
    unittest.main()
'''

WORKING = '''import unittest

from clean import clean_csv


class TestCleanCsv(unittest.TestCase):
    def test_blank_rows_removed(self):
        rows = clean_csv("name,date\\n\\nAli,2024-01-05\\n   ,   \\n")
        self.assertEqual(len(rows), 1)

    def test_date_normalisation(self):
        self.assertEqual(clean_csv("name,date\\nAli,1403/05/12\\n")[0]["date"], "1403-05-12")
        self.assertEqual(clean_csv("name,date\\nAli,12/05/2024\\n")[0]["date"], "2024-05-12")

    def test_cells_trimmed(self):
        rows = clean_csv("name,note\\n Ali ,  text  \\n")
        self.assertEqual(rows[0], {"name": "Ali", "note": "text"})


if __name__ == "__main__":
    unittest.main()
'''

target = Path.cwd() / "test_clean.py"
if attempt <= 1:
    target.write_text(BROKEN, encoding="utf-8")
    print("wrote test_clean.py (draft: imports clean_rows which does not exist yet)")
else:
    target.write_text(WORKING, encoding="utf-8")
    print("wrote test_clean.py with 3 unittest cases against clean_csv")
