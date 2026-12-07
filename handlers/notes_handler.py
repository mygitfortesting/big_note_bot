"""
Хендлеры заметок: главное меню, карточка, правка полей, скриншот,
удаление заметки и поиск по TITLE.

Все обращения к таблице идут через ``NoteRepository``: здесь нет ни gspread,
ни номеров колонок. ``user_id`` всегда берётся из события Telegram
(``from_user.id``), поэтому один пользователь не может открыть лист другого.

Модуль остаётся точкой входа пакета: он собирает общий ``router`` из
роутеров мастера и источников и реэкспортирует публичные символы.
``ai_router`` подключается только в ``bot.register_routers``.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from aiogram import F, Router, types
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext

from handlers.notes_common import (
    NON_EDITABLE_HEADERS,
    NoteContext,
    NoteStates,
    clean_value,
    note_context,
    note_title,
    open_main_menu,
    repo_of,
    status_from_slug,
    write_note_cell,
    write_user_id,
)
from handlers.sources_handler import (
    show_source_screen,
    show_sources_manage,
    sources_router,
)
from handlers.wizard_handler import (
    ask_new_source,
    ask_note_source,
    ask_note_title,
    start_note_wizard,
    wizard_router,
)
from services import buttons, keyboards
from services.callback import Cb
from services.sheets import (
    SOURCE_HEADER,
    STATUS_HEADER,
    STATUS_VALUES,
    Note,
    NoteRepository,
    normalize_status,
    screen_column_index,
    source_column_index,
    status_column_index,
)
from services.telegram_io import (
    ack_callback,
    alert,
    send_error_message,
    send_parts,
    show_main_menu,
    status_message,
    user_lock,
)
from services.text_utils import code_list, escape_html, split_messages, with_min_width

logger = logging.getLogger(__name__)

card_router = Router(name="notes_card")

#: Общий роутер пакета: мастер ➔ источники ➔ карточка и поиск.
#: ✨ AI Note подключается только в ``bot.register_routers`` — до
#: ``notes_handler.router``, чтобы ``AiStates`` перехватывались раньше поиска.
router = Router(name="notes")
router.include_router(wizard_router)
router.include_router(sources_router)
router.include_router(card_router)


def _neighbor_notes(notes: list[Note], note_id: str) -> tuple[Note | None, Note | None]:
    """Возвращает предыдущую и следующую заметки в упорядоченном списке."""
    current_index = next(
        (index for index, note in enumerate(notes) if note.note_id == note_id),
        None,
    )
    if current_index is None:
        return None, None
    previous = notes[current_index - 1] if current_index > 0 else None
    next_index = current_index + 1
    following = notes[next_index] if next_index < len(notes) else None
    return previous, following


# --- Главное меню ---


async def send_main_menu(event: types.Message | types.CallbackQuery) -> None:
    """Показывает главное меню (кнопки: Add note, Notes by source, ...).

    Сборка текста и клавиатуры живёт в ``notes_common.open_main_menu`` —
    там же берут её мастер и ✨ AI Note (без лишних реэкспортов).
    """
    await open_main_menu(event)


# --- Карточка заметки ---


async def show_note(event: types.Message | types.CallbackQuery, note_id: str) -> None:
    """
    Отправляет карточку заметки.

    В тексте — только заполненные колонки. Если заполнена SCREEN (там file_id
    фото Telegram), отправляем само фото с этой подписью.
    """
    repo = repo_of(event)
    if repo is None:
        return
    try:
        ctx = await asyncio.to_thread(note_context, repo, note_id)
    except Exception as e:
        await send_error_message(event, e)
        return
    if ctx is None:
        await show_main_menu(event, buttons.NOTE_NOT_FOUND, keyboards.back_to_main())
        return
    prev_note_id = None
    next_note_id = None
    if ctx.source:
        try:
            source_notes = await asyncio.to_thread(repo.list_by_source, ctx.source)
        except Exception as e:
            await send_error_message(event, e)
            return
        prev_note, next_note = _neighbor_notes(source_notes, ctx.note_id)
        prev_note_id = prev_note.note_id if prev_note is not None else None
        next_note_id = next_note.note_id if next_note is not None else None
    text = ctx.card_text()
    # Заполненный статус добавляет в клавиатуру кнопку «Clear status».
    markup = keyboards.note_card(
        ctx.note_id, ctx.source, prev_note_id, next_note_id, status=ctx.status
    )
    # Утиная типизация: у кнопки есть message, у обычного сообщения — нет.
    # ``answer_photo`` проверяем через getattr (вызываемость, а не isinstance),
    # чтобы работали и двойники в тестах, и mypy видел конкретный метод.
    target = event.message if isinstance(event, types.CallbackQuery) else event
    answer_photo = getattr(target, "answer_photo", None)
    if ctx.screen and callable(answer_photo):
        try:
            await answer_photo(ctx.screen, caption=text, reply_markup=markup)
            return
        except Exception as e:
            # file_id мог устареть (фото удалено) — показываем хотя бы текст
            logger.warning("answer_photo failed for %s: %s", ctx.screen, e)
    await send_parts(event, text, markup)


@card_router.callback_query(F.data.startswith(f"{Cb.NOTE_VIEW}:"))
async def cb_note_view(callback: types.CallbackQuery, state: FSMContext) -> None:
    await ack_callback(callback)
    await state.clear()
    ref = Cb.parse_note(callback.data or "", Cb.NOTE_VIEW)
    if ref is None:
        return
    await show_note(callback, ref.note_id)


@card_router.callback_query(
    F.data.startswith(f"{Cb.NOTE_PREV}:") | F.data.startswith(f"{Cb.NOTE_NEXT}:")
)
async def cb_note_neighbor(callback: types.CallbackQuery, state: FSMContext) -> None:
    """Открывает соседнюю заметку по текущему отсортированному списку источника."""
    await ack_callback(callback)
    data = callback.data or ""
    prefix = Cb.NOTE_PREV if data.startswith(f"{Cb.NOTE_PREV}:") else Cb.NOTE_NEXT
    ref = Cb.parse_note(data, prefix)
    if ref is None:
        return
    await state.clear()
    repo = repo_of(callback)
    if repo is None:
        return
    try:
        ctx = await asyncio.to_thread(note_context, repo, ref.note_id)
        if ctx is None or not ctx.source:
            await show_note(callback, ref.note_id)
            return
        source_notes = await asyncio.to_thread(repo.list_by_source, ctx.source)
    except Exception as e:
        await send_error_message(callback, e)
        return
    previous, following = _neighbor_notes(source_notes, ref.note_id)
    neighbor = previous if prefix == Cb.NOTE_PREV else following
    if neighbor is None:
        await show_note(callback, ref.note_id)
        return
    await show_note(callback, neighbor.note_id)


# --- Правка полей ---


@card_router.callback_query(F.data.startswith(f"{Cb.NOTE_EDIT_MENU}:"))
async def cb_edit_menu(callback: types.CallbackQuery, state: FSMContext) -> None:
    """«✏️ Edit field»: выбор любой колонки, кроме ID и SCREEN."""
    await ack_callback(callback)
    ref = Cb.parse_note(callback.data or "", Cb.NOTE_EDIT_MENU)
    if ref is None:
        return
    repo = repo_of(callback)
    if repo is None:
        return
    try:
        ctx = await asyncio.to_thread(note_context, repo, ref.note_id)
    except Exception as e:
        await send_error_message(callback, e)
        return
    if ctx is None:
        return
    await show_main_menu(
        callback,
        f"✏️ <b>{escape_html(ctx.title)}</b>\n\nChoose a field to edit:",
        keyboards.edit_fields_only(ctx.editable_columns(), ctx.note_id),
    )


def _is_source_field(field: str) -> bool:
    """Колонка — это SOURCE (без учёта регистра и пробелов)."""
    return field.strip().upper() == SOURCE_HEADER


def _current_text(current: str) -> str:
    """Строка «Current: <code>...</code>» или пусто, если ячейка пустая."""
    if not current:
        return ""
    return buttons.EDIT_FIELD_CURRENT.format(current=escape_html(current))


def _source_list_text(sources: list[str]) -> str:
    """Блок с существующими источниками в ``<code>...</code>`` или пустая строка."""
    if not sources:
        return ""
    return buttons.EDIT_SOURCE_LIST.format(sources=code_list(sources))


async def _source_prompt(repo: NoteRepository, ctx: NoteContext, col_index: int) -> str:
    """Запрос нового значения SOURCE с текущим значением и списком источников."""
    try:
        sources = await asyncio.to_thread(repo.list_sources)
    except Exception as e:
        # Подсказка — бонус: без списка правка всё равно должна работать
        logger.warning("Could not list sources for the edit prompt: %s", e)
        sources = []
    return buttons.EDIT_SOURCE_PROMPT.format(
        name=escape_html(ctx.title),
        field=escape_html(SOURCE_HEADER),
        current=_current_text(ctx.current_value(col_index)),
        sources=_source_list_text(sources),
    )


@card_router.callback_query(F.data.startswith(f"{Cb.NOTE_EDIT_CELL}:"))
async def cb_edit_cell(callback: types.CallbackQuery, state: FSMContext) -> None:
    """Правка конкретной колонки: запоминаем заметку и колонку, ждём текст."""
    await ack_callback(callback)
    parsed = Cb.parse_note_cell(callback.data or "")
    if parsed is None:
        return
    note_id, col_index = parsed
    repo = repo_of(callback)
    if repo is None:
        return
    try:
        ctx = await asyncio.to_thread(note_context, repo, note_id)
    except Exception as e:
        await send_error_message(callback, e)
        return
    if ctx is None or not (1 <= col_index <= len(ctx.headers)):
        await alert(callback, buttons.COLUMN_MISSING)
        return
    field = ctx.headers[col_index - 1]
    if field.strip().upper() in NON_EDITABLE_HEADERS:
        await alert(callback, buttons.COLUMN_READ_ONLY)
        return
    is_status = field.strip().upper() == STATUS_HEADER
    await state.set_state(NoteStates.wait_value)
    await state.update_data(note_id=note_id, col_index=col_index)
    if _is_source_field(field):
        # Подсказка со списком: имя источника можно скопировать тапом.
        prompt = await _source_prompt(repo, ctx, col_index)
    else:
        prompt = buttons.EDIT_FIELD_PROMPT.format(
            name=escape_html(ctx.title),
            field=escape_html(field),
            current=_current_text(ctx.current_value(col_index)),
        )
    if is_status:
        # Статусы выбираются кнопками; текст по-прежнему можно прислать в чат.
        markup = keyboards.note_status_pick(
            note_id, normalize_status(ctx.current_value(col_index))
        )
    else:
        markup = keyboards.photo_cancel(note_id, ctx.source)
    await show_main_menu(callback, prompt, markup)


async def _edited_field(repo: NoteRepository, col_index: int) -> str:
    """Имя редактируемой колонки по её номеру (пусто, если шапку поменяли)."""
    try:
        headers = await asyncio.to_thread(repo.headers)
    except Exception as e:
        logger.warning("Could not read headers for the edit: %s", e)
        return ""
    if not 1 <= col_index <= len(headers):
        return ""
    return headers[col_index - 1]


@card_router.message(NoteStates.wait_value, F.text)
async def got_field_value(message: types.Message, state: FSMContext) -> None:
    """Записывает текст в выбранную колонку и снова открывает карточку."""
    data = await state.get_data()
    note_id = str(data.get("note_id", ""))
    col_index = int(data.get("col_index", 0) or 0)
    await state.clear()
    repo = repo_of(message)
    if repo is None or not note_id or not col_index:
        return
    field = await _edited_field(repo, col_index)
    value = clean_value(message.text)
    if _is_source_field(field) and not value:
        # SOURCE — обязательная колонка: «-» не очищает, а просит имя.
        await state.set_state(NoteStates.wait_value)
        await state.update_data(note_id=note_id, col_index=col_index)
        await status_message(message, buttons.EDIT_SOURCE_EMPTY)
        return
    user_id = write_user_id(message, repo)
    async with user_lock(user_id):
        try:
            await asyncio.to_thread(write_note_cell, repo, note_id, col_index, value)
            await status_message(message, buttons.NOTE_SAVED)
            await show_note(message, note_id)
        except Exception as e:
            await send_error_message(message, e)


# --- Скриншот ---


@card_router.callback_query(F.data.startswith(f"{Cb.NOTE_PHOTO}:"))
async def cb_photo(callback: types.CallbackQuery, state: FSMContext) -> None:
    """«🖼 Add/Replace screenshot»: ждём фото и сохраним file_id в SCREEN."""
    await ack_callback(callback)
    ref = Cb.parse_note(callback.data or "", Cb.NOTE_PHOTO)
    if ref is None:
        return
    repo = repo_of(callback)
    if repo is None:
        return
    try:
        ctx = await asyncio.to_thread(note_context, repo, ref.note_id)
    except Exception as e:
        await send_error_message(callback, e)
        return
    if ctx is None:
        return
    await state.set_state(NoteStates.wait_photo)
    await state.update_data(note_id=ref.note_id)
    await show_main_menu(
        callback,
        buttons.PHOTO_PROMPT.format(name=escape_html(ctx.title)),
        keyboards.photo_cancel(ref.note_id, ctx.source),
    )


@card_router.message(NoteStates.wait_photo, F.photo)
async def got_photo(message: types.Message, state: FSMContext) -> None:
    """
    Сохраняет ``message.photo[-1].file_id`` в колонку SCREEN.

    Берём последнее (самое большое) фото из списка размеров Telegram.
    """
    data = await state.get_data()
    note_id = str(data.get("note_id", ""))
    await state.clear()
    repo = repo_of(message)
    if repo is None or not note_id:
        return
    if not message.photo:
        await status_message(message, buttons.SEND_PHOTO)
        return
    file_id = message.photo[-1].file_id
    user_id = write_user_id(message, repo)
    async with user_lock(user_id):
        try:
            col_index = await asyncio.to_thread(screen_column, repo)
            await asyncio.to_thread(write_note_cell, repo, note_id, col_index, file_id)
            await status_message(message, buttons.PHOTO_SAVED)
            await show_note(message, note_id)
        except Exception as e:
            await send_error_message(message, e)


@card_router.message(NoteStates.wait_photo)
async def got_photo_wrong_type(message: types.Message, state: FSMContext) -> None:
    """Вместо фото прислали текст — просим фото ещё раз."""
    await status_message(message, buttons.SEND_PHOTO_SCREEN)


def screen_column(repo: NoteRepository) -> int:
    """Номер колонки SCREEN; ValueError, если служебной колонки нет."""
    index = screen_column_index(repo.headers())
    if index is None:
        raise ValueError("Table header has no column 'SCREEN'.")
    return index


# --- Удаление заметки ---


@card_router.callback_query(F.data.startswith(f"{Cb.NOTE_DEL_ASK}:"))
async def cb_note_delete_ask(callback: types.CallbackQuery) -> None:
    """«🗑 Delete»: спрашивает подтверждение удаления заметки."""
    await ack_callback(callback)
    ref = Cb.parse_note(callback.data or "", Cb.NOTE_DEL_ASK)
    if ref is None:
        return
    repo = repo_of(callback)
    if repo is None:
        return
    try:
        ctx = await asyncio.to_thread(note_context, repo, ref.note_id)
    except Exception as e:
        await send_error_message(callback, e)
        return
    if ctx is None:
        await alert(callback, buttons.NOTE_NOT_FOUND)
        return
    prompt = buttons.DELETE_NOTE_PROMPT.format(name=escape_html(ctx.title))
    await show_main_menu(
        callback,
        with_min_width(prompt),
        keyboards.note_delete_confirm(ctx.note_id, ctx.source),
    )


# --- Статус заметки ---


#: Признаки ответа Telegram «редактировать нельзя» — тогда нужен fallback.
_NOT_MODIFIED_MARKERS = ("message is not modified",)
#: Лимит подписи к фото в Telegram — короче обычного текста сообщения.
CAPTION_LIMIT = 1024


def _is_not_modified(error: Exception) -> bool:
    """Telegram вернул «message is not modified» — содержимое уже совпадает."""
    text = str(error).lower()
    return any(marker in text for marker in _NOT_MODIFIED_MARKERS)


async def _edit_card_message(msg: Any, text: str, markup: Any) -> bool:
    """Перерисовывает текущее сообщение на месте; ``True``, если нужен fallback.

    Фото правится только подписью; если карточка не влезает в лимит caption,
    обновляем хотя бы кнопки. Неизменённое содержимое — тихо игнорируем.
    """
    try:
        if bool(getattr(msg, "photo", None)):
            if len(text) <= CAPTION_LIMIT:
                await msg.edit_caption(caption=text, reply_markup=markup)
            else:
                await msg.edit_reply_markup(reply_markup=markup)
        else:
            await msg.edit_text(text, reply_markup=markup)
    except TelegramBadRequest as e:
        if _is_not_modified(e):
            return False
        logger.warning("Could not edit the note card in place: %s", e)
        return True
    return False


async def _set_note_status(
    callback: types.CallbackQuery, note_id: str, status: str
) -> None:
    """Пишет ``status`` в STATUS под ``user_lock`` и обновляет карточку на месте."""
    repo = repo_of(callback)
    if repo is None:
        return
    user_id = write_user_id(callback, repo)
    try:
        async with user_lock(user_id):
            headers = await asyncio.to_thread(repo.headers)
            col_index = status_column_index(headers)
            if col_index is None:
                raise ValueError(f"Table header has no column '{STATUS_HEADER}'.")
            await asyncio.to_thread(write_note_cell, repo, note_id, col_index, status)
            ctx = await asyncio.to_thread(note_context, repo, note_id)
            if ctx is None:
                raise ValueError(buttons.NOTE_NOT_FOUND)
            source_notes = (
                await asyncio.to_thread(repo.list_by_source, ctx.source)
                if ctx.source
                else []
            )
    except Exception as e:
        await send_error_message(callback, e)
        return
    prev_note, next_note = _neighbor_notes(source_notes, ctx.note_id)
    prev_note_id = prev_note.note_id if prev_note is not None else None
    next_note_id = next_note.note_id if next_note is not None else None
    text = ctx.card_text()
    markup = keyboards.note_card(
        ctx.note_id, ctx.source, prev_note_id, next_note_id, status=ctx.status
    )
    msg = callback.message
    # Утиная типизация (как в ``show_note``): у настоящего сообщения и
    # двойника в тестах есть ``edit_text``, у типа-заглушки — нет.
    editable = msg is not None and callable(getattr(msg, "edit_text", None))
    # Длинную карточку на месте не показать — тогда обычная отправка.
    if editable and len(split_messages(text)) <= 1:
        if not await _edit_card_message(msg, text, markup):
            return
    await show_note(callback, note_id)


@card_router.callback_query(F.data.startswith(f"{Cb.NOTE_STATUS}:"))
async def cb_note_status(
    callback: types.CallbackQuery, state: FSMContext | None = None
) -> None:
    """Кнопка статуса устанавливает выбранное значение и сбрасывает ввод."""
    await ack_callback(callback)
    if state is not None:
        await state.clear()
    parsed = Cb.parse_note_status(callback.data or "")
    if parsed is None:
        return
    note_id, raw = parsed
    status = status_from_slug(raw)
    if status not in STATUS_VALUES:
        return
    await _set_note_status(callback, note_id, status)


@card_router.callback_query(F.data.startswith(f"{Cb.NOTE_STATUS_CLEAR}:"))
async def cb_note_status_clear(
    callback: types.CallbackQuery, state: FSMContext | None = None
) -> None:
    """«Clear status»: очищает колонку STATUS и перерисовывает карточку."""
    await ack_callback(callback)
    if state is not None:
        await state.clear()
    ref = Cb.parse_note(callback.data or "", Cb.NOTE_STATUS_CLEAR)
    if ref is None:
        return
    await _set_note_status(callback, ref.note_id, "")


@card_router.callback_query(F.data.startswith(f"{Cb.NOTE_DEL}:"))
async def cb_note_delete(callback: types.CallbackQuery, state: FSMContext) -> None:
    """«🗑 Delete note»: удаляет строку заметки и возвращает к источнику."""
    await ack_callback(callback)
    await state.clear()
    ref = Cb.parse_note(callback.data or "", Cb.NOTE_DEL)
    if ref is None:
        return
    repo = repo_of(callback)
    if repo is None:
        return
    note_id = ref.note_id
    user_id = write_user_id(callback, repo)
    async with user_lock(user_id):
        try:
            ctx = await asyncio.to_thread(note_context, repo, note_id)
            source = ctx.source if ctx is not None else ref.source
            await asyncio.to_thread(repo.delete, note_id)
        except Exception as e:
            await send_error_message(callback, e)
            return
    await status_message(callback, buttons.NOTE_DELETED)
    if not source:
        await send_main_menu(callback)
        return
    await show_source_screen(callback, state, repo, source)


# --- Поиск заметки по заголовку (текстом в чат) ---


@card_router.message(StateFilter(None), F.text)
async def search_by_title(message: types.Message, state: FSMContext) -> None:
    """
    Текст вне диалога — поиск заметки по TITLE.

    Одно совпадение открывает карточку сразу, несколько — пронумерованный
    список с кнопками-номерами, ни одного — понятное сообщение.
    """
    query = (message.text or "").strip()
    if not query or query.startswith("/"):
        return  # команды обрабатываются своими хендлерами
    data = await state.get_data()
    note_ids = data.get("source_note_ids")
    try:
        number = int(query)
    except ValueError:
        number = 0
    if note_ids and number >= 1 and number <= len(note_ids):
        await show_note(message, note_ids[number - 1])
        return
    repo = repo_of(message)
    if repo is None:
        return
    try:
        snapshot = await asyncio.to_thread(repo.all_values)
        found = await asyncio.to_thread(repo.find_by_title_or_contact, query, snapshot)
    except Exception as e:
        await send_error_message(message, e)
        return
    if not found:
        await show_main_menu(
            message,
            buttons.NOTHING_FOUND.format(query=escape_html(query)),
            keyboards.search_not_found(),
        )
        return
    if len(found) == 1:
        await show_note(message, found[0].note_id)
        return
    headers = repo.headers(snapshot)
    source_col = source_column_index(headers)
    lines = [
        f"{index}. <code>{escape_html(note_title(note, headers))}</code> "
        f"(<i>{escape_html(note.value(source_col).strip())}</i>)"
        for index, note in enumerate(found, start=1)
    ]
    header = buttons.SEARCH_RESULTS.format(count=len(found))
    text = header + "\n\n" + "\n".join(lines)
    markup = keyboards.search_results([note.note_id for note in found])
    await send_parts(message, text, markup)


# --- Общие служебные утилиты ---


@card_router.callback_query(F.data == Cb.CANCEL_INPUT)
async def cb_cancel(callback: types.CallbackQuery, state: FSMContext) -> None:
    """«Отмена» под запросом ввода: меню вместо ожидания текста."""
    await ack_callback(callback)
    await state.clear()
    await send_main_menu(callback)


__all__ = [
    "NoteContext",
    "NoteStates",
    "ask_new_source",
    "ask_note_source",
    "ask_note_title",
    "router",
    "send_main_menu",
    "show_note",
    "show_sources_manage",
    "start_note_wizard",
]
