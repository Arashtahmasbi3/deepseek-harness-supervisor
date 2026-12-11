"""آزمون‌های واحد برای ماژول hello."""

import unittest

from hello import add


class TestAdd(unittest.TestCase):
    """آزمون‌های تابع add."""

    def test_add_positive_numbers(self):
        """جمع دو عدد مثبت."""
        self.assertEqual(add(2, 3), 5)

    def test_add_negative_and_positive(self):
        """جمع یک عدد منفی و یک عدد مثبت."""
        self.assertEqual(add(-1, 1), 0)


if __name__ == "__main__":
    unittest.main()
