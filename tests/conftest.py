"""Спільні фікстури для інтеграційних тестів (in-memory SQLite).

Використовує ``aiosqlite`` + ``StaticPool``, щоб усі з'єднання поділяли
єдину in-memory базу даних. Зовнішній PostgreSQL чи OpenRouter не потрібні.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from sqlalchemy import event
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import StaticPool

from src.db.base import Base
from src.db.models import Expense, Receipt, User  # noqa: F401 — реєстрація моделей


@pytest.fixture
async def engine():
    """Асинхронний двигун in-memory SQLite зі спільним пулом з'єднань."""
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )

    # Увімкнення зовнішніх ключів для коректної роботи ON DELETE CASCADE.
    @event.listens_for(engine.sync_engine, "connect")
    def _enable_foreign_keys(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    yield engine
    await engine.dispose()


@pytest.fixture
async def session(engine) -> AsyncIterator[AsyncSession]:
    """Окрема асинхронна сесія для кожного тесту."""
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as session:
        yield session
