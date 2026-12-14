"""تست‌های واحد برای تابع add در ماژول add."""

import unittest

import add


class TestAdd(unittest.TestCase):
    """تست رفتار تابع add با اعداد صحیح، اعشاری و منفی."""

    def test_add_integers(self):
        """جمع دو عدد صحیح باید مقدار درست برگرداند."""
        self.assertEqual(add.add(2, 3), 5)

    def test_add_floats(self):
        """جمع دو عدد اعشاری باید مقدار درست برگرداند."""
        self.assertEqual(add.add(1.5, 2.5), 4.0)

    def test_add_negatives(self):
        """جمع اعداد منفی و ترکیب منفی با مثبت باید درست باشد."""
        self.assertEqual(add.add(-2, -3), -5)
        self.assertEqual(add.add(-4, 1), -3)

    def test_add_zero_boundary(self):
        """حالت مرزی صفر: جمع صفر با صفر باید صفر شود."""
        self.assertEqual(add.add(0, 0), 0)
        self.assertEqual(add.add(0, -5), -5)

    def test_add_invalid_input_raises_type_error(self):
        """ورودی غیرعددی باید با TypeError و پیام ثابت رد شود."""
        for a, b in [("a", 1), (None, 1), (1, "b"), (1, None)]:
            with self.subTest(a=a, b=b):
                with self.assertRaises(TypeError) as context:
                    add.add(a, b)
                self.assertEqual(str(context.exception), "ورودی‌ها باید عدد باشند.")


if __name__ == "__main__":
    unittest.main()
