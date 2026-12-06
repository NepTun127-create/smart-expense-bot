"""Обробники статистики, періодів, останніх витрат та видалення."""

from html import escape

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message
from sqlalchemy.ext.asyncio import AsyncSession

from src.bot.keyboards.inline import period_keyboard, recent_keyboard
from src.services.analytics_service import AnalyticsService, Period

analytics_router = Router(name="analytics")


async def _send_period_menu(message: Message) -> None:
    """Надсилає меню вибору періоду аналітики."""
    await message.answer("Оберіть період:", reply_markup=period_keyboard())


@analytics_router.message(Command("stats"))
async def cmd_stats(message: Message, session: AsyncSession) -> None:
    """Команда /stats — показує меню вибору періоду."""
    await _send_period_menu(message)


@analytics_router.message(F.text == "📊 Статистика")
async def handle_stats_button(message: Message, session: AsyncSession) -> None:
    """Кнопка «Статистика» — показує меню вибору періоду."""
    await _send_period_menu(message)


@analytics_router.callback_query(F.data.startswith("period:"))
async def handle_period_selection(
    callback: CallbackQuery, session: AsyncSession
) -> None:
    """Обробляє вибір періоду та надсилає зведення + діаграму."""
    await callback.answer()
    if callback.from_user is None or callback.message is None:
        return

    period: Period = callback.data.split(":", maxsplit=1)[1]  # type: ignore[assignment]
    summary = await AnalyticsService.get_summary(
        callback.from_user.id, session, period
    )
    chart = await AnalyticsService.generate_chart(
        callback.from_user.id, session, period
    )

    await callback.message.answer(summary)
    if chart is not None:
        await callback.message.answer_photo(chart)


@analytics_router.message(F.text == "🕓 Останні витрати")
async def handle_recent_button(message: Message, session: AsyncSession) -> None:
    """Кнопка «Останні витрати» — список останніх записів із видаленням."""
    if message.from_user is None:
        return
    await _show_recent(message.from_user.id, session, message)


async def _build_recent(
    user_id: int, session: AsyncSession
) -> tuple[str, InlineKeyboardMarkup | None]:
    """Формує текст списку останніх витрат та клавіатуру видалення."""
    expenses = await AnalyticsService.get_recent(user_id, session)
    if not expenses:
        return "Поки що немає витрат. Надішліть чек!", None

    lines = []
    for expense in expenses:
        date = expense.expense_date.strftime("%d.%m.%Y")
        lines.append(
            f"#{expense.id} · {date} · {escape(expense.category)} · "
            f"{expense.amount:.2f} грн"
        )
    text = "🕓 Останні витрати:\n" + "\n".join(lines)
    return text, recent_keyboard(expenses)


async def _show_recent(user_id: int, session: AsyncSession, message: Message) -> None:
    """Виводить останні витрати та клавіатуру видалення."""
    text, keyboard = await _build_recent(user_id, session)
    await message.answer(text, reply_markup=keyboard)


@analytics_router.callback_query(F.data.startswith("del:"))
async def handle_delete_expense(
    callback: CallbackQuery, session: AsyncSession
) -> None:
    """Видаляє витрату та оновлює список."""
    if callback.from_user is None or callback.message is None:
        await callback.answer()
        return

    try:
        expense_id = int(callback.data.split(":", maxsplit=1)[1])
    except ValueError:
        await callback.answer()
        return

    deleted = await AnalyticsService.delete_expense(
        callback.from_user.id, session, expense_id
    )
    await callback.answer("Витрату видалено ✅" if deleted else "Витрату не знайдено")
    # Оновлюємо оригінальне повідомлення, прибираючи застарілу inline-клавіатуру
    # (захист від повторного кліку по вже видаленій витраті).
    text, keyboard = await _build_recent(callback.from_user.id, session)
    await callback.message.edit_text(text, reply_markup=keyboard)
