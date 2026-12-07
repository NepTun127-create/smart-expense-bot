"""Per-user serialization with cleanup and cancellable receipt I/O."""
import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field

from aiogram.fsm.storage.base import BaseEventIsolation, StorageKey


@dataclass
class _Entry:
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    users: int = 0


@dataclass
class _Lease:
    entry: _Entry
    owner: asyncio.Task
    held: bool = True


class ReceiptEventIsolation(BaseEventIsolation):
    """Keep state mutations serialized, releasing the lease during slow OCR."""

    def __init__(self) -> None:
        self._entries: dict[StorageKey, _Entry] = {}
        self._lease: ContextVar[_Lease | None] = ContextVar('receipt_lease', default=None)
        self._ocr_tasks: dict[StorageKey, asyncio.Task] = {}

    @asynccontextmanager
    async def lock(self, key: StorageKey) -> AsyncIterator[None]:
        entry = self._entries.setdefault(key, _Entry())
        entry.users += 1
        lease = None
        token = None
        try:
            await entry.lock.acquire()
            lease = _Lease(entry, asyncio.current_task())
            token = self._lease.set(lease)
            yield
        finally:
            if token is not None:
                self._lease.reset(token)
            if lease is not None and lease.held:
                entry.lock.release()
            entry.users -= 1
            if entry.users == 0:
                self._entries.pop(key, None)

    @asynccontextmanager
    async def during_ocr(self, key: StorageKey) -> AsyncIterator[None]:
        """Let cancel/navigation run while I/O waits; reacquire before FSM writes."""
        task = asyncio.current_task()
        self._ocr_tasks[key] = task
        lease = self._lease.get()
        release = lease is not None and lease.owner is task and lease.held
        if release:
            lease.entry.lock.release()
            lease.held = False
        try:
            yield
        finally:
            try:
                if release:
                    await lease.entry.lock.acquire()
                    lease.held = True
            finally:
                if self._ocr_tasks.get(key) is task:
                    self._ocr_tasks.pop(key, None)

    def cancel_receipt(self, key: StorageKey) -> None:
        task = self._ocr_tasks.get(key)
        if task is not None and task is not asyncio.current_task() and not task.done():
            task.cancel()

    async def close(self) -> None:
        tasks = [task for task in self._ocr_tasks.values() if not task.done()]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._ocr_tasks.clear()
        self._entries.clear()


receipt_isolation = ReceiptEventIsolation()
