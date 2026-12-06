"""Regression coverage for EXP-23: never silently replace an open receipt."""

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage

from src.bot.handlers.receipts import (
    ReceiptFSM,
    handle_cancel,
    handle_document_receipt,
    handle_photo_receipt,
)


@pytest.fixture
async def receipt_state():
    storage = MemoryStorage()
    state = FSMContext(storage, StorageKey(bot_id=1, chat_id=7, user_id=7))
    yield state
    await storage.close()


def incoming(kind):
    return SimpleNamespace(
        from_user=None,
        photo=[SimpleNamespace(file_id="second-photo")],
        document=SimpleNamespace(
            file_id="second-pdf", mime_type="application/pdf", file_name="second.pdf"
        ),
        answer=AsyncMock(),
    )


@pytest.mark.parametrize("kind", ["photo", "pdf"])
@pytest.mark.parametrize("pending", [
    ReceiptFSM.processing,
    ReceiptFSM.waiting_for_manual_amount,
    ReceiptFSM.waiting_for_confirm,
])
async def test_second_receipt_preserves_first(receipt_state, kind, pending):
    first = {"file_id": "first", "amount": Decimal("100"), "merchant": "FIRST"}
    await receipt_state.set_state(pending)
    await receipt_state.set_data(first)
    message = incoming(kind)
    handler = handle_photo_receipt if kind == "photo" else handle_document_receipt
    with patch("src.bot.handlers.receipts.OcrService.process_receipt", new_callable=AsyncMock) as ocr:
        await handler(message, receipt_state, AsyncMock(), AsyncMock())
    assert await receipt_state.get_data() == first
    assert await receipt_state.get_state() == pending.state
    ocr.assert_not_awaited()
    assert "Скасувати" in message.answer.await_args.args[0]


@pytest.mark.parametrize("kind", ["photo", "pdf"])
async def test_cancel_then_new_receipt_is_allowed(receipt_state, kind):
    await receipt_state.set_state(ReceiptFSM.waiting_for_confirm)
    await receipt_state.set_data({"file_id": "first", "amount": Decimal("100")})
    message = incoming(kind)
    await handle_cancel(message, receipt_state)
    handler = handle_photo_receipt if kind == "photo" else handle_document_receipt
    parsed = {"amount": Decimal("200"), "merchant": "SECOND", "category": "Інше"}
    with patch("src.bot.handlers.receipts.OcrService.process_receipt", new_callable=AsyncMock, return_value=parsed):
        await handler(message, receipt_state, AsyncMock(), AsyncMock())
    assert await receipt_state.get_state() == ReceiptFSM.waiting_for_confirm.state
    assert (await receipt_state.get_data())["file_id"] == "second-" + kind
    assert (await receipt_state.get_data())["amount"] == Decimal("200")


async def test_missing_ocr_amount_still_allows_manual_entry(receipt_state):
    message = incoming("photo")
    parsed = {"amount": Decimal("0"), "merchant": None, "category": None}
    with patch("src.bot.handlers.receipts.OcrService.process_receipt", new_callable=AsyncMock, return_value=parsed):
        await handle_photo_receipt(message, receipt_state, AsyncMock(), AsyncMock())
    assert await receipt_state.get_state() == ReceiptFSM.waiting_for_manual_amount.state


async def test_wrong_document_type_does_not_claim_state(receipt_state):
    message = incoming("pdf")
    message.document.mime_type = "text/plain"
    await handle_document_receipt(message, receipt_state, AsyncMock(), AsyncMock())
    assert await receipt_state.get_state() is None
    assert "PDF" in message.answer.await_args.args[0]
