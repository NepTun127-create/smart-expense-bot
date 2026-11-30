"""Інтеграційні тести витрат та аналітики (in-memory SQLite).

Перевіряють повний ланцюжок ``users → receipts → expenses``, каскадне
видалення, формування текстової аналітики та генерацію PNG-діаграми
``matplotlib`` (включно з випадком, коли витрат ще немає).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from aiogram.types import BufferedInputFile
from sqlalchemy import delete

from src.db.models.receipt import Expense, Receipt
from src.db.models.user import User
from src.services.analytics_service import AnalyticsService
from src.services.expense_service import ExpenseService


async def _create_expense(
    session,
    *,
    user_id: int = 123456789,
    amount: str = "125.50",
    category: str = "Їжа",
    description: str | None = "АТБ",
) -> Expense:
    """Допоміжна функція: створює витрату через сервісний шар."""
    return await ExpenseService.create_expense(
        session,
        user_id=user_id,
        file_id="file_1",
        amount=Decimal(amount),
        category=category,
        description=description,
    )


class TestExpenseService:
    """Створення користувача, чека та витрати."""

    async def test_create_expense_creates_full_chain(self, session) -> None:
        expense = await _create_expense(session)

        assert expense.id is not None
        assert expense.amount == Decimal("125.50")
        assert expense.category == "Їжа"
        assert expense.description == "АТБ"

        # Користувач створений автоматично (upsert).
        user = await session.get(User, 123456789)
        assert user is not None

        # Чек створений і пов'язаний із витратою.
        receipt = await session.get(Receipt, expense.receipt_id)
        assert receipt is not None
        assert receipt.user_id == 123456789

    async def test_expense_date_autofilled(self, session) -> None:
        """Дата витрати заповнюється поточною датою, якщо не передана."""
        expense = await _create_expense(session)
        assert expense.expense_date == date.today()

    async def test_expense_date_explicit(self, session) -> None:
        """Явно передана дата зберігається без змін."""
        expense = await ExpenseService.create_expense(
            session,
            user_id=1,
            file_id="f",
            amount=Decimal("10.00"),
            category="Інше",
            expense_date=date(2024, 1, 15),
        )
        assert expense.expense_date == date(2024, 1, 15)

    async def test_category_normalized_before_save(self, session) -> None:
        """Емодзі та зайві пробіли в категорії очищуються на рівні сервісу."""
        expense = await _create_expense(session, category="  🍔 Їжа  ")
        assert expense.category == "Їжа"

    async def test_zero_amount_rejected(self, session) -> None:
        with pytest.raises(ValueError):
            await _create_expense(session, amount="0.00")

    async def test_negative_amount_rejected(self, session) -> None:
        with pytest.raises(ValueError):
            await _create_expense(session, amount="-5.00")


class TestCascadeDelete:
    """Каскадне видалення ``users → receipts → expenses``."""

    async def test_deleting_user_cascades(self, session) -> None:
        expense = await _create_expense(session, user_id=42)
        receipt_id = expense.receipt_id
        expense_id = expense.id

        # Переконуємось, що записи існують.
        assert await session.get(User, 42) is not None
        assert await session.get(Receipt, receipt_id) is not None
        assert await session.get(Expense, expense_id) is not None

        await session.execute(delete(User).where(User.telegram_id == 42))
        await session.commit()
        # Скидаємо identity map, щоб ``session.get`` перечитав дані з БД
        # (bulk-delete не синхронізує кеш пов'язаних об'єктів).
        session.expire_all()

        assert await session.get(User, 42) is None
        assert await session.get(Receipt, receipt_id) is None
        assert await session.get(Expense, expense_id) is None


class TestAnalyticsService:
    """Текстова аналітика та генерація діаграми."""

    async def test_summary_empty(self, session) -> None:
        summary = await AnalyticsService.get_summary(999, session)
        assert "витрат немає" in summary

    async def test_summary_with_data(self, session) -> None:
        await _create_expense(session, user_id=7, amount="100.00", category="Їжа")
        await _create_expense(session, user_id=7, amount="50.00", category="Транспорт")

        summary = await AnalyticsService.get_summary(7, session)
        assert "Їжа" in summary
        assert "Транспорт" in summary
        assert "150.00" in summary  # загальна сума

    async def test_chart_empty_returns_none(self, session) -> None:
        chart = await AnalyticsService.generate_chart(999, session)
        assert chart is None

    async def test_chart_returns_png_bytes(self, session) -> None:
        await _create_expense(session, user_id=8, amount="100.00", category="Їжа")

        chart = await AnalyticsService.generate_chart(8, session)
        assert isinstance(chart, BufferedInputFile)
        assert chart.filename == "expenses_chart.png"
        # PNG-сигнатура на початку байтів.
        assert chart.data[:8] == b"\x89PNG\r\n\x1a\n"

    async def test_recent_orders_newest_first(self, session) -> None:
        first = await _create_expense(session, user_id=9, amount="10.00")
        second = await _create_expense(session, user_id=9, amount="20.00")

        recent = await AnalyticsService.get_recent(9, session)
        assert [e.id for e in recent] == [second.id, first.id]

    async def test_delete_expense(self, session) -> None:
        expense = await _create_expense(session, user_id=10)

        assert await AnalyticsService.delete_expense(10, session, expense.id) is True
        assert await session.get(Expense, expense.id) is None

        # Повторне видалення — False (ідемпотентність).
        assert await AnalyticsService.delete_expense(10, session, expense.id) is False

    async def test_delete_expense_foreign_user_forbidden(self, session) -> None:
        expense = await _create_expense(session, user_id=11)

        # Інший користувач не може видалити чужу витрату.
        assert await AnalyticsService.delete_expense(999, session, expense.id) is False
        assert await session.get(Expense, expense.id) is not None
