"""Тести парсингу сум, валідації та нормалізації даних.

Покриває чисті (pure) функції з ``src.utils.helpers`` без зовнішніх
залежностей: парсинг грошових сум, відхилення некоректних значень,
нормалізацію категорій (видалення емодзі) та граничні значення.
"""

from decimal import Decimal

import pytest

from src.utils.helpers import (
    MAX_AMOUNT,
    normalize_category,
    parse_amount,
    validate_manual_amount,
)


class TestValidateManualAmount:
    """Строга валідація суми, введеної користувачем вручну."""

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("125,50", "125.50"),      # кома як десятковий роздільник
            ("125.50", "125.50"),      # крапка як десятковий роздільник
            ("125,5", "125.50"),       # одна цифра після коми → доповнення нулем
            ("1 234,56", "1234.56"),   # пробіл як тисячний роздільник
            ("  42  ", "42.00"),       # пробіли по краях
            ("125,505", "125.51"),     # округлення до копійок (ROUND_HALF_UP)
            ("0.01", "0.01"),          # мінімальна додатна сума
            ("9999999999.99", "9999999999.99"),  # максимально допустима сума
        ],
    )
    def test_valid_amounts(self, raw: str, expected: str) -> None:
        result = validate_manual_amount(raw)
        assert result.is_valid
        assert result.amount == Decimal(expected)
        assert result.error is None

    @pytest.mark.parametrize(
        "raw",
        [
            "0",          # нуль
            "0.00",       # нуль із копійками
            "-50",        # від'ємне ціле
            "-0.01",      # від'ємні копійки
            "+0.00",      # плюс-нуль
            "abc",        # текст замість числа
            "12a",        # число з домішкою літер
            "12.34.56",   # кілька роздільників
            "",           # порожній рядок
            "   ",        # лише пробіли
            "1,2,3",      # кілька ком
        ],
    )
    def test_zero_negative_or_text_rejected(self, raw: str) -> None:
        result = validate_manual_amount(raw)
        assert not result.is_valid
        assert result.amount is None
        assert result.error is not None

    def test_too_large_rejected(self) -> None:
        result = validate_manual_amount(str(MAX_AMOUNT + Decimal("0.01")))
        assert not result.is_valid
        assert result.amount is None

    def test_max_amount_accepted(self) -> None:
        result = validate_manual_amount(str(MAX_AMOUNT))
        assert result.is_valid
        assert result.amount == MAX_AMOUNT

    def test_non_breaking_space_handled(self) -> None:
        """Нерозривний пробіл (U+00A0) трактується як звичайний."""
        result = validate_manual_amount("1\u00a0234,56")
        assert result.is_valid
        assert result.amount == Decimal("1234.56")


class TestParseAmount:
    """Нестрогий парсер для результатів OCR/LLM."""

    def test_comma_returns_decimal(self) -> None:
        assert parse_amount("125,50") == Decimal("125.50")

    def test_dot_returns_decimal(self) -> None:
        assert parse_amount("125.50") == Decimal("125.50")

    def test_negative_returns_none(self) -> None:
        assert parse_amount("-50") is None

    def test_zero_returns_none(self) -> None:
        assert parse_amount("0") is None

    def test_invalid_returns_none(self) -> None:
        assert parse_amount("не число") is None

    def test_none_returns_none(self) -> None:
        assert parse_amount(None) is None


class TestNormalizeCategory:
    """Нормалізація назв категорій (видалення емодзі та пробілів)."""

    def test_strips_emoji(self) -> None:
        assert normalize_category("🍔 Їжа") == "Їжа"

    def test_strips_multiple_emoji(self) -> None:
        assert normalize_category("🚗🚗 Транспорт 🚗") == "Транспорт"

    def test_collapses_whitespace(self) -> None:
        assert normalize_category("  Їжа   та   напої  ") == "Їжа та напої"

    def test_empty_after_clean_returns_none(self) -> None:
        assert normalize_category("🍔🍔🍔") is None

    def test_none_returns_none(self) -> None:
        assert normalize_category(None) is None

    def test_plain_text_unchanged(self) -> None:
        assert normalize_category("Продукти") == "Продукти"
