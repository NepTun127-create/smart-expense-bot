"""Сервіс агрегації даних та генерації діаграм для аналітики."""

from __future__ import annotations

import io
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from html import escape
from typing import Literal

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from aiogram.types import BufferedInputFile
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models.receipt import Expense, Receipt
from src.utils.helpers import normalize_category

# Сучасна м'яка палітра для кругової діаграми.
_PALETTE = ["#4E79A7", "#F28E2B", "#59A14F", "#E15759", "#76B7B2", "#EDC948"]

Period = Literal["week", "month", "all"]


class AnalyticsService:
    """Обчислює та форматує аналітичні показники витрат."""

    @staticmethod
    def _since(period: Period) -> datetime | None:
        """Повертає нижню межу періоду або ``None`` для «весь час»."""
        now = datetime.now(timezone.utc)
        if period == "week":
            return now - timedelta(days=7)
        if period == "month":
            return now - timedelta(days=30)
        return None

    @staticmethod
    async def _category_totals(
        user_id: int, session: AsyncSession, period: Period = "all"
    ) -> list[tuple[str, Decimal]]:
        """Повертає суми витрат, згруповані за категоріями (за спаданням)."""
        stmt = (
            select(Expense.category, func.sum(Expense.amount).label("total"))
            .join(Receipt, Receipt.id == Expense.receipt_id)
            .where(Receipt.user_id == user_id)
        )
        since = AnalyticsService._since(period)
        if since is not None:
            stmt = stmt.where(Expense.created_at >= since)
        stmt = stmt.group_by(Expense.category).order_by(
            func.sum(Expense.amount).desc()
        )
        result = await session.execute(stmt)
        return [(category, total) for category, total in result.all()]

    @staticmethod
    async def get_summary(
        user_id: int, session: AsyncSession, period: Period = "all"
    ) -> str:
        """Повертає текстове зведення із загальною сумою та розбивкою відсотків."""
        totals = await AnalyticsService._category_totals(user_id, session, period)
        if not totals:
            return "📊 За цей період витрат немає. Надішліть чек!"

        grand = sum((total for _, total in totals), Decimal("0.00"))
        lines = [
            f"{escape(normalize_category(cat) or cat)}: {total:.2f} грн "
            f"({(total / grand * 100):.1f}%)"
            for cat, total in totals
        ]
        header = (
            "📊 Статистика витрат"
            + (
                " (за тиждень)" if period == "week"
                else " (за місяць)" if period == "month"
                else ""
            )
            + ":\n"
        )
        return header + "\n".join(lines) + f"\n\n💰 Загалом: {grand:.2f} грн"

    @staticmethod
    async def generate_chart(
        user_id: int, session: AsyncSession, period: Period = "all"
    ) -> BufferedInputFile | None:
        """Формує PNG-діаграму витрат за категоріями."""
        totals = await AnalyticsService._category_totals(user_id, session, period)
        if not totals:
            return None

        labels = [normalize_category(cat) or cat for cat, _ in totals]
        values = [float(total) for _, total in totals]

        figure, ax = plt.subplots(figsize=(6, 6), dpi=120)
        _, _, autotexts = ax.pie(
            values,
            labels=labels,
            autopct="%1.1f%%",
            startangle=90,
            colors=_PALETTE[: len(labels)],
            pctdistance=0.75,
            textprops={"fontsize": 10},
        )
        for text in autotexts:
            text.set_color("white")
            text.set_fontsize(9)
        ax.axis("equal")

        buffer = io.BytesIO()
        figure.savefig(buffer, format="png", bbox_inches="tight", transparent=True)
        plt.close(figure)
        buffer.seek(0)
        return BufferedInputFile(buffer.read(), filename="expenses_chart.png")

    @staticmethod
    async def get_recent(
        user_id: int, session: AsyncSession, limit: int = 10
    ) -> list[Expense]:
        """Повертає останні витрати користувача (новіші першими)."""
        stmt = (
            select(Expense)
            .join(Receipt, Receipt.id == Expense.receipt_id)
            .where(Receipt.user_id == user_id)
            .order_by(Expense.created_at.desc(), Expense.id.desc())
            .limit(limit)
        )
        result = await session.execute(stmt)
        return list(result.scalars().all())

    @staticmethod
    async def delete_expense(
        user_id: int, session: AsyncSession, expense_id: int
    ) -> bool:
        """Видаляє витрату, якщо вона належить користувачу.

        Returns:
            bool: ``True``, якщо витрату видалено; ``False`` — якщо не знайдено.
        """
        stmt = (
            delete(Expense)
            .where(
                Expense.id == expense_id,
                Expense.receipt_id.in_(
                    select(Receipt.id).where(Receipt.user_id == user_id)
                ),
            )
        )
        result = await session.execute(stmt)
        await session.commit()
        return result.rowcount > 0
