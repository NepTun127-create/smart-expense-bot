"""Concurrent receipt processing must allow cancel without losing serialization."""
import asyncio
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage

from src.bot.event_isolation import ReceiptEventIsolation, receipt_isolation
from src.bot.handlers.receipts import (
    ReceiptFSM,
    handle_cancel,
    handle_document_receipt,
    handle_photo_receipt,
)
from src.services.ocr_service import OcrService


def incoming(file_id):
    file = SimpleNamespace(file_id=file_id,file_size=10,mime_type='application/pdf',file_name='test.pdf')
    return SimpleNamespace(from_user=None,photo=[file],document=file,
                           answer=AsyncMock(return_value=SimpleNamespace(message_id=100)))


@pytest.mark.parametrize('kind', ['photo','pdf'])
async def test_cancel_during_ocr_allows_next_receipt(kind):
    storage=MemoryStorage()
    key=StorageKey(bot_id=1,chat_id=77,user_id=77)
    state=FSMContext(storage,key)
    started=asyncio.Event()
    async def stalled(**kwargs):
        started.set()
        await asyncio.sleep(10)
    handler=handle_photo_receipt if kind=='photo' else handle_document_receipt
    async def first_upload():
        async with receipt_isolation.lock(key):
            await handler(incoming('first'),state,AsyncMock(),AsyncMock())
    with patch.object(OcrService,'process_receipt',side_effect=stalled):
        task=asyncio.create_task(first_upload())
        await asyncio.wait_for(started.wait(),timeout=0.5)
        async def cancel():
            async with receipt_isolation.lock(key):
                await handle_cancel(incoming('cancel'),state)
        await asyncio.wait_for(cancel(),timeout=0.5)
        await asyncio.wait_for(task,timeout=0.5)
    assert await state.get_state() is None
    with patch.object(OcrService,'process_receipt',new_callable=AsyncMock,
                      return_value={'amount':Decimal('5'),'merchant':'NEW','category':'Їжа'}):
        async with receipt_isolation.lock(key):
            await handler(incoming('second'),state,AsyncMock(),AsyncMock())
    assert (await state.get_data())['file_id']=='second'
    assert await state.get_state()==ReceiptFSM.waiting_for_confirm.state
    assert key not in receipt_isolation._entries
    assert key not in receipt_isolation._ocr_tasks
    await storage.close()


async def test_many_users_leave_no_unused_locks():
    isolation=ReceiptEventIsolation()
    for user in range(1000):
        async with isolation.lock(StorageKey(bot_id=1,chat_id=user,user_id=user)):
            pass
    assert isolation._entries=={}
    await isolation.close()


async def test_waiter_cancellation_does_not_remove_active_lock():
    isolation=ReceiptEventIsolation()
    key=StorageKey(bot_id=1,chat_id=1,user_id=1)
    started=asyncio.Event()
    release=asyncio.Event()
    async def owner():
        async with isolation.lock(key):
            started.set()
            await release.wait()
    async def waiter():
        async with isolation.lock(key):
            pytest.fail('A waiter must not enter the owned lock')
    task=asyncio.create_task(owner())
    await started.wait()
    waiting=asyncio.create_task(waiter())
    await asyncio.sleep(0)
    waiting.cancel()
    with pytest.raises(asyncio.CancelledError):
        await waiting
    assert isolation._entries[key].users==1
    release.set()
    await task
    assert isolation._entries=={}


async def test_navigation_runs_during_ocr_but_second_upload_does_not_replace_first():
    storage=MemoryStorage()
    key=StorageKey(bot_id=1,chat_id=78,user_id=78)
    state=FSMContext(storage,key)
    started,release=asyncio.Event(),asyncio.Event()
    first,second=incoming('first'),incoming('second')
    async def stalled(**kwargs):
        started.set()
        await release.wait()
        return {'amount':Decimal('5'),'merchant':'FIRST','category':'Їжа'}
    async def run_first():
        async with receipt_isolation.lock(key):
            await handle_photo_receipt(first,state,AsyncMock(),AsyncMock())
    with patch.object(OcrService,'process_receipt',side_effect=stalled) as ocr:
        task=asyncio.create_task(run_first())
        await started.wait()
        async def run_second():
            async with receipt_isolation.lock(key):
                await handle_photo_receipt(second,state,AsyncMock(),AsyncMock())
        await asyncio.wait_for(run_second(),timeout=0.5)
        assert 'Скасувати' in second.answer.await_args.args[0]
        assert ocr.await_count==1
        release.set()
        await task
    assert (await state.get_data())['file_id']=='first'
    assert receipt_isolation._entries=={}
    await storage.close()


async def test_exception_releases_lock():
    isolation=ReceiptEventIsolation()
    key=StorageKey(bot_id=1,chat_id=1,user_id=1)
    with pytest.raises(RuntimeError):
        async with isolation.lock(key):
            raise RuntimeError('test')
    assert isolation._entries=={}
