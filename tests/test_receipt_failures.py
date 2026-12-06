"""Regression scenarios for invalid files, stale buttons and failed writes."""
import asyncio
import io
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from aiogram.dispatcher.event.bases import UNHANDLED
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage
from PIL import Image

from src.bot.handlers import receipts
from src.services.expense_service import ExpenseService
from src.services.ocr_service import OcrService, _to_decimal
from tests.test_ocr_service import _make_pdf_with_text

MAX_BYTES = 10 * 1024 * 1024


@pytest.fixture
async def state():
    storage = MemoryStorage()
    context = FSMContext(storage, StorageKey(bot_id=1, chat_id=7, user_id=7))
    yield context
    await storage.close()


def incoming(kind, size=1):
    file = SimpleNamespace(file_id='test-file', file_size=size,
                           mime_type='application/pdf', file_name='test.pdf')
    return SimpleNamespace(from_user=None, photo=[file], document=file, answer=AsyncMock())


def callback(action, message_id=100):
    return SimpleNamespace(data=action, from_user=SimpleNamespace(id=7),
                           answer=AsyncMock(), message=SimpleNamespace(
                               message_id=message_id, edit_text=AsyncMock()))


def pdf_pages(count):
    objects = [b'<< /Type /Catalog /Pages 2 0 R >>',
               ('<< /Type /Pages /Kids [' + ' '.join(f'{4+i*2} 0 R' for i in range(count))
                + f'] /Count {count} >>').encode(),
               b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>']
    content = b'BT /F1 12 Tf 72 720 Td (Total: 10.00) Tj ET'
    for i in range(count):
        objects.extend([
            (f'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {5+i*2} 0 R '
             '/Resources << /Font << /F1 3 0 R >> >> >>').encode(),
            b'<< /Length '+str(len(content)).encode()+b' >>\nstream\n'+content+b'\nendstream'])
    out = bytearray(b'%PDF-1.4\n')
    offsets = []
    for number, obj in enumerate(objects, 1):
        offsets.append(len(out))
        out += f'{number} 0 obj\n'.encode()+obj+b'\nendobj\n'
    start = len(out)
    out += f'xref\n0 {len(objects)+1}\n0000000000 65535 f \n'.encode()
    for offset in offsets:
        out += f'{offset:010d} 00000 n \n'.encode()
    out += f'trailer\n<< /Size {len(objects)+1} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n'.encode()
    return bytes(out)


@pytest.mark.parametrize('kind', ['photo', 'pdf'])
@pytest.mark.parametrize('size,accepted', [(MAX_BYTES, True), (MAX_BYTES+1, False), (0, False)])
async def test_file_size_boundaries(state, kind, size, accepted):
    message = incoming(kind, size)
    handler = receipts.handle_photo_receipt if kind == 'photo' else receipts.handle_document_receipt
    with patch.object(OcrService, 'process_receipt', new_callable=AsyncMock,
                      return_value=OcrService._fallback()) as ocr:
        await handler(message, state, AsyncMock(), AsyncMock())
    assert bool(ocr.await_count) == accepted
    if not accepted:
        assert await state.get_state() is None
        assert await state.get_data() == {}
        assert message.answer.await_count == 1


@pytest.mark.parametrize('action,handler', [
    ('confirm:change', receipts.handle_change_amount),
    ('confirm:cancel', receipts.handle_confirm_cancel),
    ('category:Їжа', receipts.handle_category_selection),
])
async def test_old_card_buttons_cannot_modify_new_draft(state, action, handler):
    data = {'file_id': 'new-receipt', 'amount': Decimal('42'), 'card_message_id': 200}
    await state.set_state(receipts.ReceiptFSM.waiting_for_confirm)
    await state.set_data(data)
    cb = callback(action, 100)
    with patch.object(ExpenseService, 'create_expense', new_callable=AsyncMock) as save:
        if action.startswith('category:'):
            await handler(cb, state, AsyncMock())
        else:
            await handler(cb, state)
    assert await state.get_state() == receipts.ReceiptFSM.waiting_for_confirm.state
    assert await state.get_data() == data
    save.assert_not_awaited()
    cb.message.edit_text.assert_not_awaited()


async def test_expired_change_button_does_not_create_empty_draft(state):
    cb = callback('confirm:change')
    await receipts.handle_change_amount(cb, state)
    assert await state.get_state() is None


async def test_failed_write_preserves_draft_and_retry_saves_once(state):
    data = {'file_id': 'first', 'amount': Decimal('41.75'), 'merchant': 'TEST',
            'card_message_id': 100}
    await state.set_state(receipts.ReceiptFSM.waiting_for_confirm)
    await state.set_data(data)
    cb, session = callback('category:Їжа'), AsyncMock()
    with patch.object(ExpenseService, 'create_expense', new_callable=AsyncMock,
                      side_effect=[RuntimeError('test write failure'), None]) as save:
        await receipts.handle_category_selection(cb, state, session)
        assert await state.get_data() == data
        assert await state.get_state() == receipts.ReceiptFSM.waiting_for_confirm.state
        session.rollback.assert_awaited_once()
        await receipts.handle_category_selection(cb, state, session)
        await receipts.handle_category_selection(cb, state, session)
        assert save.await_count == 2  # one failure and one success, no duplicate
        assert await state.get_state() is None


async def test_card_escapes_merchant_and_binds_message_id(state):
    message = incoming('photo')
    message.answer.return_value = SimpleNamespace(message_id=100)
    await receipts._store_parsed_receipt(state, message, amount=Decimal('5'),
        merchant='A&B <shop>', category='<food>', file_id='f', file_name=None)
    text = message.answer.await_args.args[0]
    assert 'A&amp;B &lt;shop&gt;' in text
    assert '&lt;food&gt;' in text
    assert (await state.get_data())['card_message_id'] == 100


@pytest.mark.parametrize('value', ['NaN', 'sNaN', 'Infinity', '-Infinity', '-1', '10000000000'])
def test_invalid_ocr_amount_returns_zero(value):
    assert _to_decimal(value) == Decimal('0.00')


def test_ocr_rounding_matches_manual_amount():
    assert _to_decimal('125.505') == Decimal('125.51')


@pytest.mark.parametrize('kind,data', [
    ('photo', b''), ('photo', b'not an image'),
    ('pdf', b''), ('pdf', b'%PDF-1.4 broken'),
    ('pdf', pdf_pages(2)), ('pdf', pdf_pages(3)),
])
async def test_invalid_content_is_rejected_without_llm(monkeypatch, kind, data):
    monkeypatch.setattr('src.services.ocr_service.get_settings',
                        lambda: SimpleNamespace(openrouter_api_key='test-not-a-secret'))
    with patch.object(OcrService, '_download_file', new_callable=AsyncMock, return_value=data), \
         patch.object(OcrService, '_call_llm', new_callable=AsyncMock, return_value='{"amount":5}') as llm:
        with pytest.raises(ValueError):
            await OcrService.process_receipt(None, 'fixture', kind == 'photo')
        llm.assert_not_awaited()


async def test_protected_pdf_rejected_before_llm(monkeypatch):
    data = (Path(__file__).parent/'password.pdf').read_bytes()
    monkeypatch.setattr('src.services.ocr_service.get_settings',
                        lambda: SimpleNamespace(openrouter_api_key='test-not-a-secret'))
    with patch.object(OcrService, '_download_file', new_callable=AsyncMock, return_value=data), \
         patch.object(OcrService, '_call_llm', new_callable=AsyncMock, return_value='{"amount":5}') as llm:
        with pytest.raises(ValueError):
            await OcrService.process_receipt(None, 'fixture', False)
        llm.assert_not_awaited()


async def test_invalid_file_is_explained_and_next_receipt_allowed(state):
    # Import at runtime so the baseline suite still collects before the fix.
    from src.services.ocr_service import ReceiptInputError
    message = incoming('pdf')
    with patch.object(OcrService, 'process_receipt', new_callable=AsyncMock,
                      side_effect=ReceiptInputError('PDF пошкоджений.')):
        await receipts.handle_document_receipt(message, state, AsyncMock(), AsyncMock())
    assert await state.get_state() is None
    assert 'пошкоджений' in message.answer.await_args.args[0]


async def test_total_ocr_timeout_returns_fallback_without_blocking_loop(monkeypatch):
    monkeypatch.setattr('src.services.ocr_service.get_settings',
                        lambda: SimpleNamespace(openrouter_api_key='test-not-a-secret'))
    monkeypatch.setattr('src.services.ocr_service._OCR_TIMEOUT_SECONDS', 0.02, raising=False)
    async def stalled(*args, **kwargs):
        await asyncio.sleep(10)
    with patch.object(OcrService, '_download_file', side_effect=stalled):
        result = await asyncio.wait_for(OcrService.process_receipt(None, 'file', True), timeout=0.5)
    assert result == OcrService._fallback()


@pytest.mark.parametrize('kind', ['photo', 'pdf'])
async def test_valid_real_content_reaches_llm(monkeypatch, kind):
    if kind == 'pdf':
        data = _make_pdf_with_text('TEST SHOP Total: 5.00')
    else:
        output = io.BytesIO()
        Image.new('RGB', (40,40), 'white').save(output, format='JPEG')
        data = output.getvalue()
    monkeypatch.setattr('src.services.ocr_service.get_settings',
                        lambda: SimpleNamespace(openrouter_api_key='test-not-a-secret'))
    with patch.object(OcrService, '_download_file', new_callable=AsyncMock, return_value=data), \
         patch.object(OcrService, '_call_llm', new_callable=AsyncMock,
                      return_value='{"amount":5,"merchant":"TEST SHOP"}') as llm:
        result = await OcrService.process_receipt(None, 'fixture', kind=='photo')
    assert result['amount'] == Decimal('5.00')
    llm.assert_awaited_once()


@pytest.mark.parametrize('size,accepted', [(MAX_BYTES, True), (MAX_BYTES+1, False)])
async def test_actual_download_size_is_checked_when_metadata_missing(monkeypatch, size, accepted):
    out = io.BytesIO()
    Image.new('RGB', (40,40), 'white').save(out, format='JPEG')
    data = out.getvalue() + b'\x00'*(size-len(out.getvalue()))
    monkeypatch.setattr('src.services.ocr_service.get_settings',
                        lambda: SimpleNamespace(openrouter_api_key='test-not-a-secret'))
    with patch.object(OcrService, '_download_file', new_callable=AsyncMock, return_value=data), \
         patch.object(OcrService, '_call_llm', new_callable=AsyncMock, return_value='{"amount":5}') as llm:
        if accepted:
            assert (await OcrService.process_receipt(None, 'fixture', True))['amount'] == Decimal('5')
            llm.assert_awaited_once()
        else:
            with pytest.raises(ValueError):
                await OcrService.process_receipt(None, 'fixture', True)
            llm.assert_not_awaited()


@pytest.mark.parametrize('text', ['/stats', '📊 Статистика', '🕓 Останні витрати', None])
async def test_manual_entry_does_not_consume_navigation(state, text):
    await state.set_state(receipts.ReceiptFSM.waiting_for_manual_amount)
    message = SimpleNamespace(text=text, photo=None, document=None, answer=AsyncMock())
    result = await receipts.receipts_router.propagate_event(
        'message', message, state=state, raw_state=receipts.ReceiptFSM.waiting_for_manual_amount.state,
        session=AsyncMock(), bot=AsyncMock())
    assert result is UNHANDLED
    message.answer.assert_not_awaited()
    assert await state.get_state() == receipts.ReceiptFSM.waiting_for_manual_amount.state


@pytest.mark.parametrize('amount', ['NaN', 'Infinity', '-1', '10000000000'])
async def test_invalid_service_amount_does_not_write(session, amount):
    with pytest.raises(ValueError):
        await ExpenseService.create_expense(session,user_id=7,file_id='f',amount=Decimal(amount),category='Їжа')


async def test_user_database_failure_releases_processing(state):
    message = incoming('photo')
    message.from_user = SimpleNamespace(id=7,username='test',full_name='TEST')
    with patch('src.bot.handlers.receipts.ensure_user_exists',new_callable=AsyncMock,
               side_effect=RuntimeError('test database unavailable')):
        await receipts.handle_photo_receipt(message,state,AsyncMock(),AsyncMock())
    assert await state.get_state() is None
    assert await state.get_data() == {}
    assert 'ще раз' in message.answer.await_args.args[0]
