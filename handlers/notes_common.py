"""
Общие утилиты хендлеров заметок: состояния, репозиторий, карточка.

Модуль не содержит роутера: он собирает ``NoteStates`` и ``NoteContext`` и
предоставляет хелперы, которыми пользуются ``notes_handler``,
``wizard_handler``, ``sources_handler`` и ``columns_handler``: ``repo_of``,
``column_service_of``, ``open_main_menu``, ``write_user_id`` (ключ
``user_lock``) и ``render_or_send`` (перерисовка сообщения кнопки вместо
отправки нового).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from aiogram import types
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.state import State, StatesGroup

from services.sheets import (
    ID_HEADER,
    SCREEN_HEADER,
    SOURCE_HEADER,
    TITLE_HEADER,
    ColumnService,
    Note,
    NoteRepository,
    normalize_status,
    screen_column_index,
    source_column_index,
    status_column_index,
    title_column_index,
)
from services.telegram_io import (
    require_from_user,
    send_parts,
    show_main_menu,
    user_id_of,
)
from services.text_utils import escape_html, note_card_text

logger = logging.getLogger(__name__)

#: Колонки, которые НЕЛЬЗЯ править текстом: ID — ключ записи,
#: SCREEN — только через приём фото (в ней file_id Telegram).
NON_EDITABLE_HEADERS = {ID_HEADER, SCREEN_HEADER}
#: Значения, которыми пользователь «очищает» ячейку.
CLEAR_VALUES = {"-", "—", "clear", "none", "пусто"}
#: Колонки, которые мастер заполнения не спрашивает (ID и SOURCE уже
#: известны, TITLE введён только что, SCREEN спрашивается отдельно).
WIZARD_SKIP_HEADERS = {ID_HEADER, SOURCE_HEADER, TITLE_HEADER}
#: Служебная колонка со скриншотом: в мастере для неё ждём фото.
SCREEN_HEADER_UPPER = SCREEN_HEADER


class NoteStates(StatesGroup):
    """Состояния ввода сценариев заметок."""

    wait_source = State()  # ввод имени нового источника
    wait_title = State()  # ввод заголовка (TITLE) заметки
    wizard_step = State()  # шаг мастера заполнения колонок новой заметки
    wait_value = State()  # ввод значения колонки
    wait_photo = State()  # ожидание фото для SCREEN
    wait_source_name = State()  # новое имя существующего источника


@dataclass(frozen=True)
class NoteContext:
    """Всё, что нужно для карточки: заметка, шапка и её строки."""

    note: Note
    headers: list[str]
    source: str

    @property
    def note_id(self) -> str:
        return self.note.note_id

    @property
    def screen(self) -> str:
        """file_id скриншота (пусто, если фото нет)."""
        index = screen_column_index(self.headers)
        return self.note.value(index).strip() if index else ""

    @property
    def title(self) -> str:
        """TITLE заметки (или «ID xxx», если заголовок пустой)."""
        return note_title(self.note, self.headers)

    @property
    def status(self) -> str:
        """Канонический статус заметки (пусто, если статуса нет)."""
        index = status_column_index(self.headers)
        if index is None:
            return ""
        return normalize_status(self.note.value(index))

    def editable_columns(self) -> list[tuple[int, str]]:
        """(номер, имя) колонок для текстовой правки — всё, кроме ID и SCREEN."""
        return [
            (index, header)
            for index, header in enumerate(self.headers, start=1)
            if header.strip().upper() not in NON_EDITABLE_HEADERS
        ]

    def card_text(self) -> str:
        """Карточка: только заполненные колонки, между полями — пустая строка."""
        return note_card_text(self.headers, self.note.values) or (
            f"<b>📝 {escape_html(self.title)}</b>"
        )

    def cell_value(self, col_index: int) -> str:
        """Текущее значение ячейки без пробелов (пусто — ячейки нет)."""
        return self.note.value(col_index).strip()

    def current_value(self, col_index: int) -> str:
        """Заполненное значение для подсказки «Current: ...» (иначе пусто)."""
        value = self.cell_value(col_index)
        return "" if value in CLEAR_VALUES else value


def repo_of(
    event: types.Message | types.CallbackQuery,
) -> NoteRepository | None:
    """Репозиторий листа пользователя события (None, если нет from_user)."""
    user = require_from_user(event)
    if user is None:
        return None
    return NoteRepository(user.id)


def column_service_of(
    event: types.Message | types.CallbackQuery,
) -> ColumnService | None:
    """Сервис колонок листа пользователя события (None, если нет from_user)."""
    user = require_from_user(event)
    if user is None:
        return None
    return ColumnService(user.id)


async def open_main_menu(event: types.Message | types.CallbackQuery) -> None:
    """Главное меню: единственная точка сборки текста и клавиатуры.

    Лениво импортирует ``buttons``/``keyboards``, чтобы модуль оставался
    чистым набором хелперов (без роутеров и клавиатур на импорте).
    """
    from services import buttons, keyboards

    await show_main_menu(event, buttons.MAIN_MENU_PROMPT, keyboards.main_menu())


def write_user_id(
    event: types.Message | types.CallbackQuery, owner: NoteRepository | ColumnService
) -> int | None:
    """Ключ ``user_lock``: ``user_id`` события, иначе — владелец листа."""
    return user_id_of(event) or owner.user_id


def source_of(headers: list[str], note: Note) -> str:
    """Источник заметки — нужен для возврата к списку и заголовка карточки."""
    return note.value(source_column_index(headers)).strip()


def note_context(repo: NoteRepository, note_id: str) -> NoteContext | None:
    """Заметка + шапка в одном снимке листа (один запрос к Sheets)."""
    note, headers = repo.get_with_headers(note_id)
    if note is None:
        return None
    return NoteContext(note=note, headers=headers, source=source_of(headers, note))


def note_title(note: Note, headers: list[str]) -> str:
    """TITLE заметки для списков и карточки (или «ID xxx», если пусто)."""
    title = note.value(title_column_index(headers)).strip()
    return title or f"ID {note.note_id}"


def source_key(source: str) -> str:
    """Ключ SOURCE для сравнений без учёта регистра и краевых пробелов."""
    return source.strip().lower()


def status_from_slug(raw: str) -> str:
    """Ключ кнопки ➔ канонический статус.

    ``"in_progress"`` преобразуется через alias нормализации; неизвестный
    ключ — пустая строка (такую заметку не покажет ни один фильтр, кроме ``All``).
    """
    return normalize_status(raw.replace("_", " "))


def note_status_of(note: Note, headers: list[str]) -> str:
    """Канонический статус заметки по текущей шапке (пусто — статуса нет)."""
    index = status_column_index(headers)
    if index is None:
        return ""
    return normalize_status(note.value(index))


def has_any_status(notes: list[Note], headers: list[str]) -> bool:
    """Есть ли в списке хоть одна заметка с поддерживаемым статусом."""
    return any(note_status_of(note, headers) for note in notes)


def row_of(repo: NoteRepository, note_id: str) -> int:
    """Номер строки заметки; ValueError, если её уже удалили."""
    row = repo.find_row(note_id)
    if row is None:
        raise ValueError(f"Note {note_id} not found.")
    return row


def write_note_cell(
    repo: NoteRepository, note_id: str, col_index: int, value: str
) -> None:
    """Синхронно пишет значение в ячейку заметки (вызывать через to_thread)."""
    repo.update_cell_at(row_of(repo, note_id), col_index, value)


async def render_or_send(
    event: types.Message | types.CallbackQuery,
    text: str,
    markup: Any = None,
    edit: bool = False,
) -> None:
    """Перерисовывает сообщение кнопки (``edit``) или отправляет новое.

    Переключение страниц и возвраты должны менять то же сообщение, поэтому
    правим его через ``edit_text`` с явным ``parse_mode="HTML"``. Отдельное
    сообщение шлём только тогда, когда Telegram отказался править текущее
    (``TelegramBadRequest``: текст не изменился, сообщение старше 48 часов,
    слишком длинный текст и т.п.) — иначе пользователь видел бы дубли.
    """
    message = _callback_message(event) if edit else None
    if message is not None:
        try:
            await message.edit_text(text, reply_markup=markup, parse_mode="HTML")
            return
        except TelegramBadRequest as e:
            logger.debug("Could not edit message: %s", e)
    await send_parts(event, text, markup)


def _callback_message(event: types.Message | types.CallbackQuery) -> Any:
    """Сообщение кнопки (None у обычного сообщения).

    Читается через ``getattr``: у двойников в тестах это обычный объект,
    а не pydantic-модель aiogram, поэтому ``isinstance`` не годится.
    """
    if not hasattr(event, "message"):
        return None
    return getattr(event, "message", None)


def clean_value(text: str | None) -> str:
    """Значение из сообщения: пробелы срезаются, «-» и др. очищают ячейку."""
    value = (text or "").strip()
    return "" if value.lower() in CLEAR_VALUES else value
