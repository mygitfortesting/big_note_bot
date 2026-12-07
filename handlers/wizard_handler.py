"""
Мастер заполнения новой заметки: выбор источника, ввод TITLE, пошаговое
заполнение колонок и кнопки «⏭ Next» / «✅ Done» / «➕ Add another note».

Модуль сам собирает ``wizard_router``. Карточку заметки открывает
``handlers.notes_handler.show_note`` (импорт внутри функций — без циклов).
Главное меню берётся из ``notes_common.open_main_menu``, а список
существующих источников форматирует ``text_utils.code_list``.
"""

from __future__ import annotations

import asyncio
import logging

from aiogram import F, Router, types
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext

from handlers.notes_common import (
    SCREEN_HEADER_UPPER,
    WIZARD_SKIP_HEADERS,
    NoteContext,
    NoteStates,
    clean_value,
    note_context,
    open_main_menu,
    repo_of,
    row_of,
    status_from_slug,
    write_user_id,
)
from services import buttons, keyboards
from services.callback import Cb, Cmd
from services.sheets import (
    STATUS_HEADER,
    STATUS_VALUES,
    NoteRepository,
    title_column_index,
)
from services.telegram_io import (
    ack_callback,
    send_error_message,
    show_main_menu,
    status_message,
    user_lock,
)
from services.text_utils import code_list, escape_html, with_min_width

logger = logging.getLogger(__name__)

wizard_router = Router(name="wizard")


async def ask_note_source(
    event: types.Message | types.CallbackQuery, state: FSMContext | None = None
) -> None:
    """
    Шаг 1 добавления заметки: выбор источника.

    Показываем кнопки всех существующих SOURCE и кнопку «➕ Новый источник».
    """
    repo = repo_of(event)
    if repo is None:
        return
    if state is not None:
        await state.clear()
    try:
        sources = await asyncio.to_thread(repo.list_sources)
        if not sources:
            await ask_new_source(event, state)
            return
        markup = keyboards.sources(sources, prefix=Cb.SRC_SELECT, with_new=True)
        await show_main_menu(event, buttons.NEW_NOTE_PROMPT, markup)
    except Exception as e:
        # Логируем стек: без него упавший сценарий выглядит как «бот молчит»
        logger.exception("Could not show sources for /add_note")
        await send_error_message(event, e)


async def ask_new_source(
    event: types.Message | types.CallbackQuery, state: FSMContext | None = None
) -> None:
    """Шаг 1 «🗂 Add source»: показываем список существующих и ждём имя."""
    if state is not None:
        await state.set_state(NoteStates.wait_source)
    repo = repo_of(event)
    if repo is None:
        return
    try:
        sources = await asyncio.to_thread(repo.list_sources)
    except Exception as e:
        # Список источников — только подсказка: экран всё равно открывается.
        logger.warning("Could not list sources for /add_source: %s", e)
        sources = []
    existing_block = ""
    if sources:
        existing_block = f"Existing: {code_list(sources)}\n"

    text = buttons.NEW_SOURCE_PROMPT.format(existing=f"{existing_block}\n")
    await show_main_menu(event, text, keyboards.new_source_cancel())


async def ask_note_title(
    event: types.Message | types.CallbackQuery, state: FSMContext, source: str
) -> None:
    """Шаг 2: просим TITLE заметки для выбранного/нового источника."""
    await state.set_state(NoteStates.wait_title)
    await state.update_data(source=source)
    await show_main_menu(
        event,
        buttons.NOTE_TITLE_PROMPT.format(source=escape_html(source)),
        keyboards.new_source_cancel(),
    )


@wizard_router.message(Command(Cmd.ADD_NOTE))
@wizard_router.callback_query(F.data == Cb.NOTE_ADD)
async def start_add_note(
    event: types.Message | types.CallbackQuery, state: FSMContext
) -> None:
    """«/add_note» и «➕ Add note»: выбор источника (кнопки) или новый."""
    if isinstance(event, types.CallbackQuery):
        await ack_callback(event)
    await ask_note_source(event, state)


@wizard_router.message(Command(Cmd.ADD_SOURCE))
@wizard_router.callback_query(F.data == Cb.SRC_ADD)
async def start_add_source(
    event: types.Message | types.CallbackQuery, state: FSMContext
) -> None:
    """«/add_source» и «🗂 Add source»: ввод имени нового источника."""
    if isinstance(event, types.CallbackQuery):
        await ack_callback(event)
    await ask_new_source(event, state)


@wizard_router.callback_query(F.data.startswith(f"{Cb.SRC_SELECT}:"))
async def cb_select_source(callback: types.CallbackQuery, state: FSMContext) -> None:
    """Выбран существующий источник при добавлении заметки."""
    await ack_callback(callback)
    source = Cb.parse_source(callback.data or "", Cb.SRC_SELECT)
    if not source:
        return
    await ask_note_title(callback, state, source)


@wizard_router.message(NoteStates.wait_title, F.text)
async def got_note_title(message: types.Message, state: FSMContext) -> None:
    """Создаём заметку выбранного источника и запускаем мастер колонок."""
    data = await state.get_data()
    source = str(data.get("source", "")).strip()
    title = (message.text or "").strip()
    await state.clear()
    if not source:
        await status_message(message, buttons.SOURCE_LOST_START)
        await open_main_menu(message)
        return
    repo = repo_of(message)
    if repo is None:
        return
    user_id = write_user_id(message, repo)
    async with user_lock(user_id):
        try:
            snapshot = await asyncio.to_thread(repo.all_values)
            duplicates = await asyncio.to_thread(
                repo.find_duplicates, source, title, "", snapshot
            )
            note_id = await asyncio.to_thread(repo.create, source, title, snapshot)
            headers = repo.headers(snapshot)
            # Тот же объект репозитория дальше: его кэш уже содержит новую заметку.
            if duplicates:
                duplicate = duplicates[0]
                await status_message(
                    message,
                    buttons.POSSIBLE_DUPLICATE.format(
                        title=escape_html(duplicate.title),
                        source=escape_html(duplicate.source),
                    ),
                )
            await start_note_wizard(
                message, repo, note_id, source, title, state, headers=headers
            )
        except Exception as e:
            await send_error_message(message, e)


# --- Шаги мастера ---


async def start_note_wizard(
    event: types.Message,
    repo: NoteRepository,
    note_id: str,
    source: str,
    title: str,
    state: FSMContext,
    headers: list[str] | None = None,
) -> None:
    """
    После ввода TITLE предлагает заполнить остальные колонки по шагам.

    Список колонок (без ID, SOURCE и TITLE), ``title`` и текущий индекс
    хранятся в FSMContext; если заполнять больше нечего — сразу карточка.
    """
    if not headers:
        headers = await asyncio.to_thread(repo.headers)
    columns = _wizard_columns(headers)
    if not columns:
        await _show_card(event, note_id)
        await state.clear()
        return
    await state.set_state(NoteStates.wizard_step)
    await state.update_data(
        note_id=note_id, source=source, title=title, columns=columns, step=0
    )
    await _ask_wizard_column(event, note_id, title, columns, 0)


def _wizard_columns(headers: list[str]) -> list[tuple[int, str]]:
    """Колонки мастера: всё, кроме ID, SOURCE и TITLE (как (номер, имя))."""
    return [
        (index, header)
        for index, header in enumerate(headers, start=1)
        if header.strip().upper() not in WIZARD_SKIP_HEADERS
    ]


async def _ask_wizard_column(
    event: types.Message | types.CallbackQuery,
    note_id: str,
    title: str,
    columns: list[tuple[int, str]],
    step: int,
) -> None:
    """Запрос значения текущей колонки мастера (или карточка, если всё)."""
    if step >= len(columns):
        return
    header = columns[step][1]
    name = _wizard_note_title(title)
    if header.strip().upper() == SCREEN_HEADER_UPPER:
        text = buttons.WIZARD_SCREEN_PROMPT.format(name=name)
        markup = keyboards.note_wizard_step(note_id)
    elif header.strip().upper() == STATUS_HEADER:
        # Шаг STATUS: кнопки статусов и «Empty» (оставить пустым).
        text = buttons.WIZARD_STATUS_PROMPT.format(name=name)
        markup = keyboards.note_wizard_status(note_id)
    else:
        text = buttons.WIZARD_FIELD_PROMPT.format(name=name, field=escape_html(header))
        markup = keyboards.note_wizard_step(note_id)
    await show_main_menu(event, with_min_width(text), markup)


def _wizard_note_title(title: str) -> str:
    """Заголовок заметки для промпта мастера — TITLE, введённый пользователем."""
    return f"New note: <b>{escape_html(title)}</b>"


async def _wizard_data(
    state: FSMContext,
) -> tuple[str, str, str, list[tuple[int, str]], int]:
    """Данные шага мастера: note_id, source, title, колонки, индекс."""
    data = await state.get_data()
    note_id = str(data.get("note_id", ""))
    source = str(data.get("source", ""))
    title = str(data.get("title", ""))
    columns = [(int(i), str(h)) for i, h in data.get("columns", [])]
    step = int(data.get("step", 0) or 0)
    return note_id, source, title, columns, step


async def _advance_wizard(
    event: types.Message | types.CallbackQuery,
    state: FSMContext,
    note_id: str,
    title: str,
    columns: list[tuple[int, str]],
    step: int,
) -> None:
    """Переход к следующей колонке или выход из мастера в карточку."""
    next_step = step + 1
    await state.update_data(step=next_step)
    if next_step >= len(columns):
        await _show_card(event, note_id)
        await state.clear()
        return
    await _ask_wizard_column(event, note_id, title, columns, next_step)


async def _show_card(event: types.Message | types.CallbackQuery, note_id: str) -> None:
    """Карточка заметки (ленивый импорт — без циклических зависимостей)."""
    from handlers.notes_handler import show_note

    await show_note(event, note_id)


@wizard_router.message(NoteStates.wizard_step, F.photo)
async def wizard_got_photo(message: types.Message, state: FSMContext) -> None:
    """Фото на шаге SCREEN: сохраняем file_id и переходим к следующей колонке."""
    _, _, _, columns, step = await _wizard_data(state)
    if step >= len(columns):
        await state.clear()
        return
    if columns[step][1].strip().upper() != SCREEN_HEADER_UPPER:
        await status_message(message, buttons.SEND_TEXT_FIELD)
        return
    if not message.photo:
        await status_message(message, buttons.SEND_PHOTO)
        return
    await _save_wizard_step(message, state, message.photo[-1].file_id)


@wizard_router.message(NoteStates.wizard_step, F.text)
async def wizard_got_text(message: types.Message, state: FSMContext) -> None:
    """Текст на обычном шаге мастера: пишем в ячейку и идём дальше."""
    _, _, _, columns, step = await _wizard_data(state)
    if step >= len(columns):
        await state.clear()
        return
    _, header = columns[step]
    if header.strip().upper() == SCREEN_HEADER_UPPER:
        await status_message(message, buttons.WIZARD_SCREEN_WRONG_TYPE)
        return
    await _save_wizard_step(message, state, clean_value(message.text))


async def _save_wizard_step(
    message: types.Message, state: FSMContext, value: str
) -> None:
    """
    Записывает значение текущей колонки мастера и переходит к следующему шагу.

    Если строку заметки потеряли и она пересоздана (новый ID), новый
    ``note_id`` сразу попадает в FSMContext: иначе следующий шаг искал бы
    старый ID и падал с «Note not found».
    """
    note_id, source, title, columns, step = await _wizard_data(state)
    if not note_id or step >= len(columns):
        await state.clear()
        return
    col_index = columns[step][0]
    repo = repo_of(message)
    if repo is None:
        return
    user_id = write_user_id(message, repo)
    async with user_lock(user_id):
        try:
            note_id = await asyncio.to_thread(
                _write_or_recreate, repo, note_id, source, title, col_index, value
            )
        except Exception as e:
            await send_error_message(message, e)
            return
    # Промежуточное «saved» не отправляем: сразу следующий шаг мастера.
    # Новый note_id — в FSMContext, иначе _advance_wizard сохранит старый.
    await state.update_data(note_id=note_id, step=step)
    await _advance_wizard(message, state, note_id, title, columns, step)


def _write_or_recreate(
    repo: NoteRepository,
    note_id: str,
    source: str,
    title: str,
    col_index: int,
    value: str,
) -> str:
    """
    Пишет значение в колонку заметки; возвращает актуальный ID заметки.

    ``locate`` уже перечитывает лист при промахе по ID, поэтому ValueError
    означает, что строку действительно потеряли (удалена вручную). Тогда
    заметка создаётся заново с тем же SOURCE/TITLE — мастер не обрывается
    на первом же поле введённым значением.
    """
    try:
        repo.update_cell_at(row_of(repo, note_id), col_index, value)
        return note_id
    except ValueError:
        new_id = repo.create(source, title)
        repo.update_cell_at(row_of(repo, new_id), col_index, value)
        return new_id


@wizard_router.message(NoteStates.wizard_step)
async def wizard_got_wrong_type(message: types.Message, state: FSMContext) -> None:
    """Не текст и не фото: просим то, что подходит текущей колонке."""
    _, _, _, columns, step = await _wizard_data(state)
    if step >= len(columns):
        await state.clear()
        return
    if columns[step][1].strip().upper() == SCREEN_HEADER_UPPER:
        await status_message(message, buttons.WIZARD_SCREEN_WRONG_TYPE)
    else:
        await status_message(message, buttons.SEND_TEXT_FIELD)


# --- Кнопки мастера ---


@wizard_router.callback_query(F.data.startswith(f"{Cb.WIZARD_NEXT}:"))
async def cb_wizard_next(callback: types.CallbackQuery, state: FSMContext) -> None:
    """«⏭ Next»: пропустить текущую колонку мастера."""
    await ack_callback(callback)
    note_id, _, title, columns, step = await _wizard_data(state)
    if not note_id:
        # FSMContext пуст (рестарт сервера): восстанавливаем шаг из листа
        note_id = Cb.parse_wizard_note_id(callback.data or "", Cb.WIZARD_NEXT) or ""
        if not note_id:
            await open_main_menu(callback)
            return
        await _restore_wizard(callback, state, note_id)
        return
    await _advance_wizard(callback, state, note_id, title, columns, step)


@wizard_router.callback_query(F.data.startswith(f"{Cb.WIZARD_STATUS}:"))
async def cb_wizard_status(callback: types.CallbackQuery, state: FSMContext) -> None:
    """Шаг STATUS: выбран статус — пишем его в STATUS и идём дальше."""
    await ack_callback(callback)
    parsed = Cb.parse_wizard_status(callback.data or "")
    if parsed is None:
        return
    note_id, raw = parsed
    status = status_from_slug(raw)
    if status not in STATUS_VALUES:
        return
    await _save_wizard_status(callback, state, status)


@wizard_router.callback_query(F.data.startswith(f"{Cb.WIZARD_STATUS_EMPTY}:"))
async def cb_wizard_status_empty(
    callback: types.CallbackQuery, state: FSMContext
) -> None:
    """«Empty»: оставляет STATUS пустым (не ✅ Done) и продвигает мастер."""
    await ack_callback(callback)
    await _save_wizard_status(callback, state, "")


async def _save_wizard_status(
    callback: types.CallbackQuery, state: FSMContext, status: str
) -> None:
    """Пишет статус (или пусто) в текущую колонку STATUS и продолжает мастер.

    Если шаг STATUS уже не текущий (старое сообщение или потерянный FSM),
    кнопка ничего не меняет: карточка заметки остаётся источником правды.
    """
    note_id, source, title, columns, step = await _wizard_data(state)
    fresh_id = ""
    if not note_id:
        # FSMContext пуст: note_id есть в callback_data — откроем карточку.
        parsed = Cb.parse_wizard_status(callback.data or "")
        if parsed is not None:
            fresh_id = parsed[0]
        else:
            fresh_id = (
                Cb.parse_wizard_note_id(callback.data or "", Cb.WIZARD_STATUS_EMPTY)
                or ""
            )
    target_id = note_id or fresh_id
    if not target_id:
        await open_main_menu(callback)
        return
    if step >= len(columns):
        await _show_card(callback, target_id)
        return
    if columns[step][1].strip().upper() != STATUS_HEADER:
        await _show_card(callback, target_id)
        return
    col_index = columns[step][0]
    repo = repo_of(callback)
    if repo is None:
        return
    user_id = write_user_id(callback, repo)
    async with user_lock(user_id):
        try:
            await asyncio.to_thread(
                _write_or_recreate, repo, target_id, source, title, col_index, status
            )
        except Exception as e:
            await send_error_message(callback, e)
            return
    await _advance_wizard(callback, state, target_id, title, columns, step)


async def _restore_wizard(
    callback: types.CallbackQuery, state: FSMContext, note_id: str
) -> None:
    """
    Продолжает мастер после потери FSMContext.

    SOURCE, TITLE и колонки берём из листа: текущий шаг неизвестен, поэтому
    начинаем с шага 1 (первые колонки просто пропускаются кнопкой Next).
    """
    repo = repo_of(callback)
    if repo is None:
        return
    try:
        ctx: NoteContext | None = await asyncio.to_thread(note_context, repo, note_id)
    except Exception as e:
        await send_error_message(callback, e)
        return
    if ctx is None:
        await _show_card(callback, note_id)
        return
    columns = _wizard_columns(ctx.headers)
    if not columns:
        await _show_card(callback, note_id)
        return
    await state.set_state(NoteStates.wizard_step)
    await state.update_data(
        note_id=note_id,
        source=ctx.source,
        title=ctx.note.value(title_column_index(ctx.headers)).strip(),
        columns=columns,
        step=1,
    )
    await _ask_wizard_column(callback, note_id, ctx.title, columns, 1)


@wizard_router.callback_query(F.data.startswith(f"{Cb.WIZARD_DONE}:"))
async def cb_wizard_done(callback: types.CallbackQuery, state: FSMContext) -> None:
    """«✅ Done»: закончить мастер и открыть готовую карточку."""
    await ack_callback(callback)
    note_id, _, _, _, _ = await _wizard_data(state)
    await state.clear()
    if not note_id:
        note_id = Cb.parse_wizard_note_id(callback.data or "", Cb.WIZARD_DONE) or ""
    if not note_id:
        await open_main_menu(callback)
        return
    await _show_card(callback, note_id)


@wizard_router.callback_query(F.data.startswith(f"{Cb.WIZARD_ANOTHER}:"))
async def cb_wizard_another(callback: types.CallbackQuery, state: FSMContext) -> None:
    """«➕ Add another note»: снова TITLE для того же источника."""
    await ack_callback(callback)
    note_id, source, _, _, _ = await _wizard_data(state)
    if not note_id:
        note_id = Cb.parse_wizard_note_id(callback.data or "", Cb.WIZARD_ANOTHER) or ""
    if not source and note_id:
        source = await _source_of_note(callback, note_id)
    if not source:
        await open_main_menu(callback)
        return
    await ask_note_title(callback, state, source)


async def _source_of_note(callback: types.CallbackQuery, note_id: str) -> str:
    """SOURCE заметки из листа (пусто, если заметки уже нет)."""
    repo = repo_of(callback)
    if repo is None:
        return ""
    try:
        ctx = await asyncio.to_thread(note_context, repo, note_id)
    except Exception as e:
        await send_error_message(callback, e)
        return ""
    return ctx.source if ctx is not None else ""


__all__ = [
    "ask_new_source",
    "ask_note_source",
    "ask_note_title",
    "start_note_wizard",
    "wizard_router",
]
