"""Обробники завантаження фото/PDF чеків, вибору категорії та збереження."""

from decimal import Decimal
from typing import Any

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from src.bot.keyboards.inline import category_keyboard
from src.db.models.user import ensure_user_exists
from src.services.expense_service import ExpenseService
from src.services.ocr_service import OcrService
from src.utils.helpers import normalize_category, validate_manual_amount

receipts_router = Router(name="receipts")

_PDF_TYPES = {"application/pdf"}


class ReceiptFSM(StatesGroup):
    """Стани обробки чека."""

    processing = State()
    waiting_for_category = State()
    waiting_for_manual_amount = State()
    waiting_for_confirm = State()


@receipts_router.message(F.text == "🧾 Додати чек")
async def handle_add_receipt_prompt(message: Message) -> None:
    """Підказує надіслати чек у відповідь на кнопку меню."""
    await message.answer(
        "Будь ласка, надішліть фотографію чека або PDF-квитанцію у цей чат."
    )


@receipts_router.message(F.text == "❌ Скасувати")
async def handle_cancel(message: Message, state: FSMContext) -> None:
    """Скасовує поточну дію та скидає FSM-стан."""
    await state.clear()
    await message.answer("Дію скасовано.")


@receipts_router.message(F.photo)
async def handle_photo_receipt(
    message: Message, state: FSMContext, bot: Bot, session: AsyncSession
) -> None:
    """Обробляє надіслану фотографію чека."""
    if not await _begin_receipt(message, state):
        return

    if message.from_user is not None:
        await ensure_user_exists(
            session,
            telegram_id=message.from_user.id,
            username=message.from_user.username,
            full_name=message.from_user.full_name,
        )

    file_id: str = message.photo[-1].file_id
    await message.answer("🔍 Розпізнаю чек, зачекайте...")

    parsed = await OcrService.process_receipt(
        bot=bot, file_id=file_id, is_photo=True
    )
    await _store_parsed_receipt(
        state,
        message,
        amount=parsed["amount"],
        merchant=parsed["merchant"],
        category=parsed["category"],
        file_id=file_id,
        file_name=None,
    )


@receipts_router.message(F.document)
async def handle_document_receipt(
    message: Message, state: FSMContext, bot: Bot, session: AsyncSession
) -> None:
    """Обробляє надісланий PDF-документ чека."""
    if message.from_user is not None:
        await ensure_user_exists(
            session,
            telegram_id=message.from_user.id,
            username=message.from_user.username,
            full_name=message.from_user.full_name,
        )

    mime_type: str = message.document.mime_type or ""
    if mime_type not in _PDF_TYPES:
        await message.answer("⚠️ Будь ласка, надішліть PDF-файл.")
        return

    if not await _begin_receipt(message, state):
        return

    file_id: str = message.document.file_id
    await message.answer("🔍 Розпізнаю PDF, зачекайте...")

    parsed = await OcrService.process_receipt(
        bot=bot, file_id=file_id, is_photo=False
    )
    await _store_parsed_receipt(
        state,
        message,
        amount=parsed["amount"],
        merchant=parsed["merchant"],
        category=parsed["category"],
        file_id=file_id,
        file_name=message.document.file_name,
    )


async def _begin_receipt(message: Message, state: FSMContext) -> bool:
    """Зберігає відкриту картку; другий чек не запускає нове розпізнавання."""
    if await state.get_state() is not None:
        await message.answer(
            "Спочатку завершіть поточний чек або натисніть «❌ Скасувати», "
            "а потім надішліть наступний."
        )
        return False
    await state.set_state(ReceiptFSM.processing)
    return True


async def _store_parsed_receipt(
    state: FSMContext,
    message: Message,
    *,
    amount: Decimal,
    merchant: str | None,
    category: str | None,
    file_id: str,
    file_name: str | None,
) -> None:
    """Зберігає проміжні дані та визначає наступний FSM-стан.

    Якщо суму не вдалося розпізнати — переводить у ручне введення; інакше
    показує розпізнані дані та пропонує підтвердити чи змінити їх.
    """
    await state.update_data(
        amount=amount,
        merchant=merchant,
        category=category,
        file_id=file_id,
        file_name=file_name,
    )

    if amount <= Decimal("0.00"):
        await state.set_state(ReceiptFSM.waiting_for_manual_amount)
        await message.answer(
            "⚠️ Не вдалося автоматично визначити суму. Будь ласка, "
            "введіть суму покупки вручну (наприклад: 250.50):"
        )
        return

    await state.set_state(ReceiptFSM.waiting_for_confirm)
    await message.answer(
        f"🔍 Розпізнано:\n"
        f"• 💰 Сума: {amount:.2f} грн\n"
        f"• 🏪 Магазин: {merchant or 'Не вказано'}\n"
        f"• 🗂 Категорія: {category or 'Не визначено'}\n\n"
        "Оберіть категорію для збереження або змініть суму:",
        reply_markup=category_keyboard(),
    )


@receipts_router.message(ReceiptFSM.waiting_for_manual_amount)
async def handle_manual_amount(message: Message, state: FSMContext) -> None:
    """Обробляє ручне введення суми після невдалого OCR або зміни суми."""
    validation = validate_manual_amount(message.text or "")

    if not validation.is_valid:
        await message.answer(
            f"⚠️ {validation.error}\nВведіть число (наприклад, 150 або 150.50):"
        )
        return

    await state.update_data(amount=validation.amount)
    await state.set_state(ReceiptFSM.waiting_for_confirm)
    await message.answer(
        f"Сума: {validation.amount:.2f} грн. Оберіть категорію витрати:",
        reply_markup=category_keyboard(),
    )


@receipts_router.callback_query(F.data == "confirm:change")
async def handle_change_amount(
    callback: CallbackQuery, state: FSMContext
) -> None:
    """Переводить користувача у ручне введення суми (зміна розпізнаної)."""
    await callback.answer()
    await state.set_state(ReceiptFSM.waiting_for_manual_amount)
    if callback.message is not None:
        await callback.message.edit_text(
            "Введіть нову суму покупки (наприклад: 250.50):"
        )


@receipts_router.callback_query(F.data == "confirm:cancel")
async def handle_confirm_cancel(
    callback: CallbackQuery, state: FSMContext
) -> None:
    """Скасовує збереження чека та скидає стан."""
    await callback.answer()
    await state.clear()
    if callback.message is not None:
        await callback.message.edit_text("Дію скасовано.")


@receipts_router.callback_query(F.data.startswith("category:"))
async def handle_category_selection(
    callback: CallbackQuery,
    state: FSMContext,
    session: AsyncSession,
) -> None:
    """Обробляє вибір категорії та зберігає витрату (ідемпотентно).

    Порядок для захисту від подвійного кліку:
      1) ``callback.answer()`` — миттєва відповідь Telegram;
      2) перевірка стану — якщо вже не ``waiting_for_confirm``, ігноруємо;
      3) читання даних і скидання стану *до* запису в БД.
    """
    await callback.answer()

    current = await state.get_state()
    if current != ReceiptFSM.waiting_for_confirm:
        return  # дубль кліку або застарілий callback

    raw_category: str = callback.data.split(":", maxsplit=1)[1]
    category: str = normalize_category(raw_category) or raw_category

    data: dict[str, Any] = await state.get_data()
    amount: Decimal = data.get("amount", Decimal("0.00"))
    merchant: str | None = data.get("merchant")
    file_id: str = data.get("file_id", "")
    file_name: str | None = data.get("file_name")

    # Скидаємо стан *до* запису в БД, щоб повторний клік не створив дублікат.
    await state.clear()

    try:
        await ExpenseService.create_expense(
            session,
            user_id=callback.from_user.id,
            file_id=file_id,
            amount=amount,
            category=category,
            description=merchant,
            file_name=file_name,
        )
    except Exception:  # noqa: BLE001
        if callback.message is not None:
            await callback.message.edit_text(
                "⚠️ Не вдалося зберегти витрату. Спробуйте ще раз."
            )
        return

    if callback.message is not None:
        await callback.message.edit_text(
            f"✅ Збережено: {amount:.2f} грн (Категорія: {category})"
        )
