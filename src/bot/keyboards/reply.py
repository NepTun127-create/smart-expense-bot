"""Фабрика постійної (reply) клавіатури головного меню."""

from aiogram.types import KeyboardButton, ReplyKeyboardMarkup


def main_menu_keyboard() -> ReplyKeyboardMarkup:
    """Головне reply-меню: додати чек, статистика, останні витрати, скасувати."""
    buttons: list[list[KeyboardButton]] = [
        [KeyboardButton(text="🧾 Додати чек"), KeyboardButton(text="📊 Статистика")],
        [KeyboardButton(text="🕓 Останні витрати"), KeyboardButton(text="❌ Скасувати")],
    ]
    return ReplyKeyboardMarkup(
        keyboard=buttons,
        resize_keyboard=True,
        input_field_placeholder="Оберіть дію",
    )
