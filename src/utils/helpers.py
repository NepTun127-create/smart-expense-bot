"""Допоміжні функції парсингу та нормалізації даних."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

# Максимально допустима сума, що поміщається у NUMERIC(12, 2):
# 10 знаків до коми + 2 після коми.
MAX_AMOUNT = Decimal("9999999999.99")

_TWO_PLACES = Decimal("0.01")

# Регулярний вираз для видалення емодзі та символів-варіацій із назв категорій.
_EMOJI_RE = re.compile(
    "["
    "\U0001F1E6-\U0001F1FF"  # прапори країн
    "\U0001F300-\U0001F5FF"  # піктограми та символи
    "\U0001F600-\U0001F64F"  # емодзі-обличчя
    "\U0001F680-\U0001F6FF"  # транспорт і символи
    "\U0001F900-\U0001F9FF"  # додаткові символи
    "\U0001FA70-\U0001FAFF"  # символи та розширення
    "\U00002600-\U000026FF"  # misc symbols
    "\U00002700-\U000027BF"  # dingbats
    "\U00002B00-\U00002BFF"  # стрілки
    "\uFE0F"  # variation selector
    "]+",
    re.UNICODE,
)


@dataclass(frozen=True)
class AmountValidation:
    """Результат валідації вручну введеної суми."""

    amount: Decimal | None
    error: str | None

    @property
    def is_valid(self) -> bool:
        """Повертає ``True``, якщо сума валідна."""
        return self.error is None


def validate_manual_amount(raw: str) -> AmountValidation:
    """Строго валідує суму, введену користувачем вручну."""
    text = (raw or "").strip()
    if not text:
        return AmountValidation(None, "Введіть суму — поле не може бути порожнім.")

    text = text.replace("\xa0", " ").replace(" ", "")

    sign = ""
    if text and text[0] in "+-":
        sign, text = text[0], text[1:]

    if not text:
        return AmountValidation(None, "Сума має бути числом, наприклад 125.50.")

    normalized = text.replace(",", ".")
    # Дозволяємо будь-яку кількість знаків після коми — нижче округлюємо.
    if not re.fullmatch(r"\d+(?:\.\d+)?", normalized):
        return AmountValidation(
            None,
            "Сума має бути числом (напр. 125.50).",
        )

    try:
        amount = Decimal(normalized).quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)
    except InvalidOperation:
        return AmountValidation(None, "Не вдалося розпізнати число.")

    if sign == "-":
        return AmountValidation(None, "Сума не може бути від'ємною.")
    if amount <= 0:
        return AmountValidation(None, "Сума має бути більшою за нуль.")
    if amount > MAX_AMOUNT:
        return AmountValidation(None, "Сума занадто велика.")

    return AmountValidation(amount, None)


def parse_amount(raw: str) -> Decimal | None:
    """Парсить грошову суму з довільного рядка (для OCR/LLM)."""
    result = validate_manual_amount(raw)
    return result.amount if result.is_valid and result.amount else None


def normalize_category(raw: str) -> str | None:
    """Очищує назву категорії від емодзі та зайвих пробілів."""
    if raw is None:
        return None
    cleaned = _EMOJI_RE.sub("", str(raw)).strip()
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned if cleaned else None
