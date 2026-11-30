"""Unit-тести гібридного OCR-сервісу (``OcrService``).

Покривають чисті функції та fallback-сценарії без реальних викликів
OpenRouter чи Telegram: витяг тексту з цифрового PDF, відновлення битого
JSON через ``json-repair``, перехід у fallback за відсутності API-ключа.
"""

from __future__ import annotations

from decimal import Decimal

from src.services.ocr_service import OcrService, _clean_str, _to_decimal


def _make_pdf_with_text(text: str) -> bytes:
    """Генерує мінімальний валідний PDF з одним текстовим об'єктом.

    Використовується для тестування ``_extract_pdf_text`` без зовнішніх
    бібліотек генерації PDF. Текст має бути ASCII-сумісним.
    """
    escaped = text.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")
    content = f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET"
    content_bytes = content.encode("latin-1")

    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>"
        ),
        (
            b"<< /Length " + str(len(content_bytes)).encode() + b" >>\nstream\n"
            + content_bytes + b"\nendstream"
        ),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]

    out = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = []
    for index, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{index} 0 obj\n".encode() + obj + b"\nendobj\n"

    xref_pos = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref_pos}\n%%EOF\n"
    ).encode()
    return bytes(out)


class TestToDecimal:
    """Безпечне перетворення значень на ``Decimal``."""

    def test_none_returns_zero(self) -> None:
        assert _to_decimal(None) == Decimal("0.00")

    def test_float_rounds_to_cents(self) -> None:
        assert _to_decimal(123.456) == Decimal("123.46")

    def test_string(self) -> None:
        assert _to_decimal("42.5") == Decimal("42.50")

    def test_invalid_returns_zero(self) -> None:
        assert _to_decimal("not-a-number") == Decimal("0.00")


class TestCleanStr:
    """Нормалізація рядкових значень."""

    def test_none(self) -> None:
        assert _clean_str(None) is None

    def test_strip(self) -> None:
        assert _clean_str("  Магазин  ") == "Магазин"

    def test_empty_returns_none(self) -> None:
        assert _clean_str("   ") is None


class TestExtractPdfText:
    """Витяг тексту з цифрового PDF через pdfplumber."""

    def test_extracts_text_from_digital_pdf(self) -> None:
        pdf = _make_pdf_with_text("Total: 125.50")
        text = OcrService._extract_pdf_text(pdf)
        assert "Total: 125.50" in text

    def test_empty_pdf_returns_empty_string(self) -> None:
        pdf = _make_pdf_with_text("")
        assert OcrService._extract_pdf_text(pdf) == ""


class TestParseResponse:
    """Парсинг JSON-відповіді LLM з відновленням через json-repair."""

    def test_valid_json(self) -> None:
        result = OcrService._parse_response(
            '{"amount": 10.5, "merchant": "АТБ", "category": "Продукти"}'
        )
        assert result["amount"] == Decimal("10.50")
        assert result["merchant"] == "АТБ"
        assert result["category"] == "Продукти"

    def test_broken_json_repaired(self) -> None:
        """Пошкоджений JSON (відсутня закриваюча дужка) відновлюється."""
        result = OcrService._parse_response(
            '{"amount": 10.5, "merchant": "АТБ", "category": "Продукти"'
        )
        assert result["amount"] == Decimal("10.50")
        assert result["merchant"] == "АТБ"

    def test_markdown_fenced_json_repaired(self) -> None:
        """JSON, обгорнутий у markdown-блок, коректно розбирається."""
        result = OcrService._parse_response(
            '```json\n{"amount": 20, "merchant": "Сільпо"}\n```'
        )
        assert result["amount"] == Decimal("20.00")
        assert result["merchant"] == "Сільпо"

    def test_garbage_returns_fallback(self) -> None:
        result = OcrService._parse_response("not json at all")
        assert result["amount"] == Decimal("0.00")
        assert result["merchant"] is None
        assert result["category"] is None

    def test_non_object_returns_fallback(self) -> None:
        result = OcrService._parse_response("[1, 2, 3]")
        assert result["amount"] == Decimal("0.00")

    def test_null_amount_returns_zero(self) -> None:
        result = OcrService._parse_response('{"amount": null, "merchant": "X"}')
        assert result["amount"] == Decimal("0.00")
        assert result["merchant"] == "X"


class TestFallback:
    """Fallback-результат OCR."""

    def test_fallback_fields(self) -> None:
        result = OcrService._fallback()
        assert result["amount"] == Decimal("0.00")
        assert result["merchant"] is None
        assert result["category"] is None


class TestProcessReceiptFallback:
    """Перехід у fallback за відсутності API-ключа."""

    async def test_no_api_key_returns_fallback(self, monkeypatch) -> None:
        """Без ``OPENROUTER_API_KEY`` сервіс одразу повертає fallback."""
        from types import SimpleNamespace

        fake_settings = SimpleNamespace(openrouter_api_key="")
        monkeypatch.setattr(
            "src.services.ocr_service.get_settings", lambda: fake_settings
        )

        result = await OcrService.process_receipt(
            bot=None, file_id="fake", is_photo=True
        )
        assert result["amount"] == Decimal("0.00")
        assert result["merchant"] is None
        assert result["category"] is None
