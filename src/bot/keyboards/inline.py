"""Фабрики inline-клавіатур (категорії, періоди, підтвердження, видалення)."""

from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from src.db.models.receipt import Expense

# Відображення «ключ категорії» -> «підпис кнопки». У БД зберігається лише
# чистий ключ (без емодзі), а смайли — тільки для відображення.
CATEGORIES: dict[str, str] = {
    "Їжа": "🍔 Їжа",
    "Транспорт": "🚗 Транспорт",
    "Житло": "🏠 Житло",
    "Розваги": "🎮 Розваги",
    "Інше": "🛒 Інше",
}

# Підписи періодів аналітики -> callback-значення.
PERIODS: dict[str, str] = {
    "За тиждень": "week",
    "За місяць": "month",
    "За весь час": "all",
}


def category_keyboard() -> InlineKeyboardMarkup:
    """Inline-клавіатура вибору категорії (``callback_data`` — чистий ключ)."""
    builder = InlineKeyboardBuilder()
    for key, label in CATEGORIES.items():
        builder.button(text=label, callback_data=f"category:{key}")
    builder.button(text="✏️ Змінити суму", callback_data="confirm:change")
    builder.button(text="❌ Скасувати", callback_data="confirm:cancel")
    builder.adjust(2)
    return builder.as_markup()


def period_keyboard() -> InlineKeyboardMarkup:
    """Inline-клавіатура вибору періоду аналітики."""
    builder = InlineKeyboardBuilder()
    for label, value in PERIODS.items():
        builder.button(text=label, callback_data=f"period:{value}")
    builder.adjust(3)
    return builder.as_markup()


def recent_keyboard(expenses: list[Expense]) -> InlineKeyboardMarkup | None:
    """Клавіатура видалення для списку останніх витрат.

    Returns:
        ``None``, якщо витрат немає (клавіатура не потрібна).
    """
    if not expenses:
        return None
    builder = InlineKeyboardBuilder()
    for expense in expenses:
        builder.button(
            text=f"🗑 #{expense.id}",
            callback_data=f"del:{expense.id}",
        )
    builder.adjust(3)
    return builder.as_markup()
