"""Тести парсингу та валідації сум і нормалізації категорій."""

from decimal import Decimal

import pytest

from src.utils.helpers import (
    MAX_AMOUNT,
    normalize_category,
    parse_amount,
    validate_manual_amount,
)


class TestValidateManualAmount:
    """Валідація суми, введеної вручну."""

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("125,50", "125.50"),   # кома як роздільник
            ("125.50", "125.50"),   # крапка як роздільник
            ("125,5", "125.50"),    # одна цифра після коми → округлення
            ("1 234,56", "1234.56"),  # пробіл як тисячний роздільник
            ("  42  ", "42.00"),    # пробіли по краях
            ("125,505", "125.51"),  # округлення до копійок (банківське)
        ],
    )
    def test_valid_amounts(self, raw: str, expected: str) -> None:
        result = validate_manual_amount(raw)
        assert result.is_valid
        assert result.amount == Decimal(expected)

    @pytest.mark.parametrize(
        "raw",
        ["0", "0.00", "-50", "-0.01", "+0.00", "abc", "12a", "", "   "],
    )
    def test_zero_negative_or_text_rejected(self, raw: str) -> None:
        result = validate_manual_amount(raw)
        assert not result.is_valid
        assert result.amount is None
        assert result.error is not None

    def test_too_large_rejected(self) -> None:
        result = validate_manual_amount(str(MAX_AMOUNT + Decimal("0.01")))
        assert not result.is_valid

    def test_max_amount_accepted(self) -> None:
        result = validate_manual_amount(str(MAX_AMOUNT))
        assert result.is_valid


class TestParseAmount:
    """Нестрогий парсер для OCR/LLM."""

    def test_comma_returns_decimal(self) -> None:
        assert parse_amount("125,50") == Decimal("125.50")

    def test_negative_returns_none(self) -> None:
        assert parse_amount("-50") is None

    def test_invalid_returns_none(self) -> None:
        assert parse_amount("не число") is None


class TestNormalizeCategory:
    """Нормалізація назв категорій."""

    def test_strips_emoji(self) -> None:
        assert normalize_category("🍔 Їжа") == "Їжа"

    def test_collapses_whitespace(self) -> None:
        assert normalize_category("  Їжа   та   напої  ") == "Їжа та напої"

    def test_empty_after_clean_returns_none(self) -> None:
        assert normalize_category("🍔🍔🍔") is None

    def test_none_returns_none(self) -> None:
        assert normalize_category(None) is None
