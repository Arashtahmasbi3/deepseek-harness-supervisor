"""توابع ریاضی ساده.

این ماژول تابع جمع را در اختیار می‌گذارد.
"""


INVALID_INPUT_MESSAGE = "ورودی‌ها باید عدد باشند."


def add(a: float, b: float) -> float:
    """حاصل جمع a و b را برمی‌گرداند و ورودی غیرعددی را با TypeError رد می‌کند."""
    if not isinstance(a, (int, float)) or not isinstance(b, (int, float)):
        raise TypeError(INVALID_INPUT_MESSAGE)
    return a + b
