"""
Клавиатуры бота. Здесь только сборка ``InlineKeyboardMarkup``:
никто не ходит в сеть и не знает про Google Sheets — на вход приходят
уже готовые строки (источники, заметки, колонки).
"""

from __future__ import annotations

from typing import Iterable, Sequence, TypeVar

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from services import buttons
from services.callback import Cb

#: Сколько кнопок показывать в одном списке (Telegram: до 100, но листать
#: такое количество неудобно, поэтому длинные списки режутся).
PAGE_SIZE = 40


def _rows(
    items: Iterable[InlineKeyboardButton], per_row: int = 1
) -> list[list[InlineKeyboardButton]]:
    """Раскладывает кнопки по рядам по ``per_row`` штук."""
    if per_row < 1:
        raise ValueError("per_row must be at least 1")
    row: list[InlineKeyboardButton] = []
    rows: list[list[InlineKeyboardButton]] = []
    for item in items:
        row.append(item)
        if len(row) == per_row:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    return rows


def _markup(rows: list[list[InlineKeyboardButton]]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _button(text: str, callback_data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=callback_data)


# --- Постоянные кнопки ---
# Каждая функция возвращает новую кнопку с фиксированным текстом и
# callback_data: меню собираются из готовых кирпичиков, без `_button(...)`
# прямо внутри списков.


def to_main_row() -> InlineKeyboardButton:
    """Кнопка «🏠 Main menu» — ведёт в главное меню."""
    return _button(buttons.TO_MAIN, Cb.TO_MAIN)


def cancel_row() -> InlineKeyboardButton:
    """Кнопка «✖️ Cancel» — отмена текущего ввода."""
    return _button(buttons.CANCEL, Cb.CANCEL_INPUT)


def add_note_button() -> InlineKeyboardButton:
    """«➕ Add note» — создать заметку (с выбором источника)."""
    return _button(buttons.ADD_NOTE, Cb.NOTE_ADD)


def add_source_button() -> InlineKeyboardButton:
    """«📂 Add source» — ввод имени нового источника."""
    return _button(buttons.ADD_SOURCE, Cb.SRC_ADD)


def new_source_button() -> InlineKeyboardButton:
    """«➕ New source» — то же действие, но ярлык экрана выбора."""
    return _button(buttons.NEW_SOURCE, Cb.SRC_ADD)


def sources_button() -> InlineKeyboardButton:
    """«🗂 Sources» — список источников с действиями."""
    return _button(buttons.SOURCES, Cb.MENU_SOURCES)


def sync_button() -> InlineKeyboardButton:
    """«🔄 Sync» — сбросить кэш и перечитать таблицу."""
    return _button(buttons.SYNC, Cb.SYNC)


def columns_button() -> InlineKeyboardButton:
    """«📊 Columns» — управление колонками листа."""
    return _button(buttons.COLUMNS, Cb.MENU_COLUMNS)


# --- ✨ AI Note ---


def ai_note_button() -> InlineKeyboardButton:
    """«✨ AI Note» — черновик из скриншота, ссылки или текста."""
    return _button(buttons.AI_NOTE, Cb.AI_NOTE)


def ai_save_button() -> InlineKeyboardButton:
    """«✅ Save» — создать заметку из черновика."""
    return _button(buttons.AI_SAVE, Cb.AI_SAVE)


def ai_change_source_button() -> InlineKeyboardButton:
    """«🗂 Change source» — выбрать другой источник для черновика."""
    return _button(buttons.AI_CHANGE_SOURCE, Cb.AI_SOURCE)


def ai_edit_title_button() -> InlineKeyboardButton:
    """«✏️ Edit title» — свой заголовок вместо предложенного моделью."""
    return _button(buttons.AI_EDIT_TITLE, Cb.AI_TITLE)


def ai_pick_source_button(index: int, source: str) -> InlineKeyboardButton:
    """Источник из списка для черновика (в callback — только номер)."""
    return _button(f"🗂 {source}", Cb.ai_source(index))


def add_column_button() -> InlineKeyboardButton:
    """«➕ Add column» — новая пользовательская колонка."""
    return _button(buttons.ADD_COLUMN, Cb.COL_ADD)


def change_order_button() -> InlineKeyboardButton:
    """«🔢 Change order» — ввод нового порядка колонок."""
    return _button(buttons.CHANGE_ORDER, Cb.COL_REORDER)


def back_to_columns_button() -> InlineKeyboardButton:
    """«⬅️ Back» из меню колонки — к списку колонок."""
    return _button(buttons.BACK, Cb.MENU_COLUMNS)


def back_to_sources_button() -> InlineKeyboardButton:
    """«⬅️ Back» — к списку источников."""
    return _button(buttons.BACK, Cb.MENU_SOURCES)


# --- Кнопки мастера заполнения новой заметки ---


def wizard_next_button(note_id: str) -> InlineKeyboardButton:
    """«⏭ Next» — пропустить текущую колонку мастера заметки ``note_id``."""
    return _button(buttons.NEXT_FIELD, Cb.wizard_next(note_id))


def wizard_done_button(note_id: str) -> InlineKeyboardButton:
    """«✅ Done» — закончить мастер заметки ``note_id`` и открыть карточку."""
    return _button(buttons.DONE_NOTE, Cb.wizard_done(note_id))


def wizard_another_button(note_id: str) -> InlineKeyboardButton:
    """«➕ Add another note» — снова TITLE для источника этой заметки."""
    return _button(buttons.ADD_ANOTHER_NOTE, Cb.wizard_another(note_id))


# --- Кнопки с параметрами ---
# Источник передаётся номером из FSMContext (0-based), заметка/колонка —
# своим ID или номером: в callback_data не попадают длинные имена.


def source_all_notes_button(index: int) -> InlineKeyboardButton:
    """«📖 Show all notes» — все заметки источника целиком."""
    return _button(buttons.SHOW_ALL_NOTES, Cb.src_all_notes(index))


def source_add_note_button(
    index: int, label: str | None = None
) -> InlineKeyboardButton:
    """«➕ Add note» сразу для источника (``label`` — ярлык экрана)."""
    return _button(label or buttons.ADD_NOTE, Cb.src_new_note(index))


def source_rename_button(index: int, label: str | None = None) -> InlineKeyboardButton:
    """Переименование источника (``label`` — ярлык экрана)."""
    return _button(label or buttons.RENAME_SOURCE, Cb.src_rename(index))


def source_delete_button(index: int) -> InlineKeyboardButton:
    """Удалить источник (с подтверждением на следующем шаге)."""
    return _button(buttons.DELETE_SOURCE, Cb.src_del(index))


def source_delete_confirm_button(index: int) -> InlineKeyboardButton:
    """«✅ Yes, delete» — подтверждение удаления источника."""
    return _button(buttons.CONFIRM_DELETE, Cb.src_del_confirm(index))


def source_back_to_manage_button(index: int) -> InlineKeyboardButton:
    """«⬅️ Back» на экран источника — отмена подтверждения удаления."""
    return _button(buttons.BACK, Cb.src_manage(index))


def note_edit_menu_button(note_id: str) -> InlineKeyboardButton:
    """«✏️ Edit field» — выбор колонки для правки."""
    return _button(buttons.EDIT_FIELD, Cb.note_edit_menu(note_id))


def note_delete_button(note_id: str) -> InlineKeyboardButton:
    """«🗑 Delete» — удалить заметку."""
    return _button(buttons.DELETE_NOTE, Cb.note_del(note_id))


def note_delete_ask_button(note_id: str) -> InlineKeyboardButton:
    """«🗑 Delete» — запросить подтверждение удаления заметки."""
    return _button(buttons.DELETE_NOTE, Cb.note_del_ask(note_id))


def note_photo_button(note_id: str) -> InlineKeyboardButton:
    """«🖼 Add/Replace screenshot» — прикрепить скриншот."""
    return _button(buttons.PHOTO, Cb.note_photo(note_id))


def note_view_back_button(note_id: str, source: str) -> InlineKeyboardButton:
    """«⬅️ Back» — из подтверждения удаления обратно в карточку.

    Источник в callback_data не едет: он нужен только текущему экрану,
    а карточка перезагружается по ``note_id``.
    """
    return _button(buttons.BACK, Cb.note_view(note_id, source))


def note_source_back_button(note_id: str) -> InlineKeyboardButton:
    """«⬅️ Back» — к заметкам источника, найденного по ``note_id``.

    Сырое имя источника в callback_data не попадает: ``:`` в названии
    ломает разбор ``prefix:<source>`` и кнопка вела бы в пустой экран.
    """
    return _button(buttons.BACK, Cb.note_back(note_id))


def column_rename_button(col_index: int) -> InlineKeyboardButton:
    """«✏️ Rename» — переименовать пользовательскую колонку."""
    return _button(buttons.RENAME_COLUMN_SHORT, Cb.col_rename(col_index))


def column_delete_button(col_index: int) -> InlineKeyboardButton:
    """«🗑 Delete» — удалить пользовательскую колонку."""
    return _button(buttons.DELETE_COLUMN_SHORT, Cb.col_del(col_index))


# --- Навигация ---


def main_menu() -> InlineKeyboardMarkup:
    """Главное меню: основные разделы."""
    rows = [
        [add_note_button(), ai_note_button()],
        [add_source_button(), sources_button()],
        [columns_button(), sync_button()],
    ]
    return _markup(rows)


def back_to_main() -> InlineKeyboardMarkup:
    """Одна кнопка «в главное меню» (справка, предупреждения)."""
    return _markup([[to_main_row()]])


def search_not_found() -> InlineKeyboardMarkup:
    """Ничего не нашлось: предложить добавить заметку или вернуться в меню."""
    return _markup([[add_note_button(), to_main_row()]])


def new_source_cancel() -> InlineKeyboardMarkup:
    """Экран ввода нового источника: отмена рядом с возвратом в меню."""
    return _markup([[cancel_row(), to_main_row()]])


def table_link(url: str) -> InlineKeyboardMarkup:
    """Ссылка на Google-таблицу."""
    row: list[InlineKeyboardButton] = []
    if url:
        row.append(InlineKeyboardButton(text=buttons.OPEN_TABLE, url=url))
    row.append(to_main_row())
    return _markup([row])


# --- Источники ---


def sources(
    items: Sequence[str],
    prefix: str = Cb.SRC_NOTES,
    with_new: bool = False,
) -> InlineKeyboardMarkup:
    """
    Список источников кнопками.

    ``with_new`` добавляет кнопку «➕ Новый источник» — режим добавления заметки:
    сначала выбираем существующий источник или создаём новый.
    """
    choose = prefix == Cb.SRC_SELECT
    items_buttons = [
        _button(
            f"🗂 {source}", Cb.src_select(source) if choose else Cb.src_notes(source)
        )
        for source in items[:PAGE_SIZE]
    ]
    rows = _rows(items_buttons, 2)
    if with_new:
        rows.append([new_source_button()])
    rows.append([cancel_row(), to_main_row()])
    return _markup(rows)


# --- Управление источниками ---

#: Сколько кнопок-номеров в одном ряду списка источников.
SOURCE_NUMBER_ROW = 8


def sources_manage(count: int) -> InlineKeyboardMarkup:
    """
    «🗂 Sources»: кнопки-номера источников + «🆕 Add source» + меню.

    В ``callback_data`` уходит только номер: имя источника может не влезть
    в 64 байта callback_data, а сам список лежит в FSMContext.
    """
    numbers = [
        _button(str(index + 1), Cb.src_manage(index))
        for index in range(min(count, PAGE_SIZE))
    ]
    rows = _rows(numbers, SOURCE_NUMBER_ROW)
    rows.append([new_source_button(), to_main_row()])
    return _markup(rows)


def source_actions(
    index: int,
    note_ids: Sequence[str] = (),
    source: str = "",
    page: int = 0,
    total: int | None = None,
) -> InlineKeyboardMarkup:
    """
    Экран источника: сразу заметки номерами и действия над источником.

    Кнопки-номера открывают карточку заметки (в callback_data — её ID),
    при нескольких страницах сразу под номерами — ряд переключения страниц,
    дальше — добавление заметки, правка/удаление источника и навигация.
    ``total`` — сколько всего заметок источника (по умолчанию — длина списка).
    """
    if total is None:
        total = len(note_ids)
    rows = _note_number_rows(note_ids, source, page)
    rows.extend(_page_rows(index, page, total, "m"))
    rows.append([source_all_notes_button(index), source_add_note_button(index)])
    rows.append([source_rename_button(index), source_delete_button(index)])
    rows.append([back_to_sources_button(), to_main_row()])
    return _markup(rows)


def source_notes_back(
    index: int,
    note_ids: Sequence[str] = (),
    source: str = "",
    page: int = 0,
    total: int | None = None,
) -> InlineKeyboardMarkup:
    """
    Полный список заметок источника: карточки пронумерованы, номера — кнопки.

    Кнопки-номера ``start..end`` текущей страницы открывают карточку
    конкретной заметки, ряд переключения страниц идёт сразу под номерами,
    внизу — возврат на экран источника и главное меню.
    """
    if total is None:
        total = len(note_ids)
    rows = _note_number_rows(note_ids, source, page)
    rows.extend(_page_rows(index, page, total, "a"))
    rows.append([source_back_to_manage_button(index), to_main_row()])
    return _markup(rows)


def source_delete_confirm(index: int) -> InlineKeyboardMarkup:
    """Подтверждение удаления источника: удалить или отменить."""
    confirm_button = source_delete_confirm_button(index)
    cancel_button = source_back_to_manage_button(index)
    return _markup([[confirm_button, cancel_button]])


# --- Заметки ---


#: Сколько кнопок-номеров заметок в одном ряду.
NOTE_NUMBER_ROW = 5


def page_count(count: int) -> int:
    """Сколько страниц по ``PAGE_SIZE`` заметок нужно для ``count`` заметок."""
    return max(1, -(-max(count, 0) // PAGE_SIZE))


def page_bounds(page: int, count: int) -> tuple[int, int, int]:
    """
    Границы страницы: ``(page, start, end)`` со сквозной нумерацией.

    ``page`` — номер страницы (0-based), ``count`` — сколько всего заметок,
    ``start`` / ``end`` — номера первой и последней заметки страницы (1-based).
    Страница за пределами списка прижимается к последней существующей.
    """
    pages = page_count(count)
    page = min(max(page, 0), pages - 1)
    start = page * PAGE_SIZE + 1
    end = min(start + PAGE_SIZE - 1, count)
    return page, start, end


_ItemT = TypeVar("_ItemT")


def page_slice(items: Sequence[_ItemT], page: int) -> tuple[list[_ItemT], int, int]:
    """``(items страницы, start, page)``: срез страницы, её сквозной старт, номер.

    Тип элементов сохраняется (``str`` для ID, ``Note`` для заметок), поэтому
    одна и та же страничная логика годится и с клавиатурами, и с текстом.
    """
    page, start, _ = page_bounds(page, len(items))
    return list(items[start - 1 : start - 1 + PAGE_SIZE]), start, page


def _note_number_rows(
    note_ids: Sequence[str], source: str, page: int = 0
) -> list[list[InlineKeyboardButton]]:
    """
    Ряды кнопок-номеров текущей страницы: номер в тексте, ID — в callback_data.

    Номера сквозные (на второй странице это 41..80), поэтому кнопка
    указывает на реальную заметку, а не на позицию внутри страницы.
    """
    page_ids, start, _ = page_slice(note_ids, page)
    numbers = [
        _numbered_note_button(position, note_id, source)
        for position, note_id in enumerate(page_ids, start=start)
    ]
    return _rows(numbers, NOTE_NUMBER_ROW)


def _page_rows(
    index: int, page: int, total: int, mode: str = "m"
) -> list[list[InlineKeyboardButton]]:
    """
    Ряд переключения страниц: «◀️ 1–40» и «41–48 ▶️».

    Показывается только когда страниц больше одной. ``total`` — сколько всего
    заметок: правая граница следующей страницы обрезается по нему
    (``min(total, ...)``), чтобы на кнопке был реальный конец диапазона
    (48 заметок -> «41–48 ▶️», а не «41–80 ▶️»).
    ``mode`` переносится в callback, чтобы страница открылась тем же экраном.
    """
    pages = page_count(total)
    if pages <= 1:
        return []
    page = min(max(page, 0), pages - 1)
    row: list[InlineKeyboardButton] = []
    if page > 0:
        prev_start, prev_end = page_bounds(page - 1, total)[1:]
        row.append(
            _button(f"◀️ {prev_start}–{prev_end}", Cb.src_page(index, page - 1, mode))
        )
    if page < pages - 1:
        next_start = (page + 1) * PAGE_SIZE + 1
        next_end = min(total, (page + 2) * PAGE_SIZE)
        row.append(
            _button(f"{next_start}–{next_end} ▶️", Cb.src_page(index, page + 1, mode))
        )
    return [row] if row else []


def _numbered_note_button(
    position: int, note_id: str, source: str
) -> InlineKeyboardButton:
    """Кнопка с порядковым номером, ведущая в карточку заметки."""
    return _button(str(position), Cb.note_view(note_id, source))


def note_card(note_id: str, source: str) -> InlineKeyboardMarkup:
    """Клавиатура карточки заметки: правка поля, скриншот, удаление и навигация."""
    back_button = note_source_back_button(note_id) if source else cancel_row()
    rows: list[list[InlineKeyboardButton]] = [
        [note_edit_menu_button(note_id), note_delete_ask_button(note_id)],
        [note_photo_button(note_id)],
        [back_button, to_main_row()],
    ]
    return _markup(rows)


def note_delete_confirm(note_id: str, source: str) -> InlineKeyboardMarkup:
    """Подтверждение удаления заметки."""
    return _markup(
        [
            [note_delete_button(note_id)],
            [note_view_back_button(note_id, source)],
        ]
    )


def edit_fields_only(
    columns: Sequence[tuple[int, str]], note_id: str
) -> InlineKeyboardMarkup:
    """Меню «✏️ Edit field»: по кнопке на каждую редактируемую колонку."""
    items = [
        _button(name, Cb.note_edit_cell(note_id, col_index))
        for col_index, name in columns
    ]
    return _markup([*_rows(items, 2), [cancel_row()]])


def photo_cancel(note_id: str, source: str) -> InlineKeyboardMarkup:
    """Отмена ввода скриншота — возврат в карточку."""
    return _markup([[note_view_back_button(note_id, source)]])


# --- Мастер заполнения ---


def note_wizard_step(note_id: str) -> InlineKeyboardMarkup:
    """
    Клавиатура шага мастера: пропустить, закончить, ещё заметка, меню.

    Ввод значения при этом присылается обычным сообщением в чат,
    поэтому кнопки только управляют сценарием. ``note_id`` едет в
    ``callback_data``: так кнопки работают и после сброса FSMContext.
    """
    return _markup(
        [
            [wizard_next_button(note_id), wizard_done_button(note_id)],
            [wizard_another_button(note_id)],
            [to_main_row()],
        ]
    )


# --- ✨ AI Note ---


def ai_draft() -> InlineKeyboardMarkup:
    """Предпросмотр черновика: сохранить, сменить источник, править TITLE."""
    return _markup(
        [
            [ai_save_button(), ai_change_source_button()],
            [ai_edit_title_button(), cancel_row()],
        ]
    )


def ai_sources(items: Sequence[str]) -> InlineKeyboardMarkup:
    """Выбор источника для черновика: кнопки + «➕ New source» и отмена."""
    items_buttons = [
        ai_pick_source_button(index, source)
        for index, source in enumerate(items[:PAGE_SIZE])
    ]
    rows = _rows(items_buttons, 2)
    rows.append([new_source_button()])
    rows.append([cancel_row(), to_main_row()])
    return _markup(rows)


# --- Колонки ---


def columns_menu(count: int) -> InlineKeyboardMarkup:
    """
    «📋 Columns»: кнопки-номера пользовательских колонок и действия над шапкой.

    В ``callback_data`` уходит позиция в списке (0-based), а не имя:
    имена колонок могут быть длинными, а лимит callback_data — 64 байта.
    «🔢 Change order» меняет порядок всего списка, поэтому живёт здесь же,
    рядом с «➕ Add column», а не в меню отдельной колонки.
    """
    numbers = [
        _button(str(position + 1), Cb.col_view(position))
        for position in range(min(count, PAGE_SIZE))
    ]
    rows = _rows(numbers, NOTE_NUMBER_ROW)
    actions = [add_column_button()]
    if count >= 2:
        actions.append(change_order_button())
    rows.append(actions)
    rows.append([to_main_row()])
    return _markup(rows)


def column_actions(col_index: int, can_delete: bool) -> InlineKeyboardMarkup:
    """
    Меню выбранной колонки: только действия над ней самой.

    Порядок меняется на главном экране ``📋 Columns``. Удаление скрыто
    для защищённых колонок (например, ``SCREEN``).
    """
    actions = [column_rename_button(col_index)]
    if can_delete:
        actions.append(column_delete_button(col_index))
    rows: list[list[InlineKeyboardButton]] = [
        actions,
        [back_to_columns_button(), to_main_row()],
    ]
    return _markup(rows)


def columns_cancel() -> InlineKeyboardMarkup:
    """Отмена ввода нового порядка колонок."""
    return _markup([[cancel_row(), to_main_row()]])


def search_results(note_ids: Sequence[str]) -> InlineKeyboardMarkup:
    """Результаты поиска по TITLE: кнопки-номера и возврат в главное меню."""
    return _markup([*_note_number_rows(note_ids, ""), [to_main_row()]])


__all__ = [
    "PAGE_SIZE",
    "add_column_button",
    "add_note_button",
    "add_source_button",
    "ai_change_source_button",
    "ai_draft",
    "ai_edit_title_button",
    "ai_note_button",
    "ai_pick_source_button",
    "ai_save_button",
    "ai_sources",
    "back_to_columns_button",
    "back_to_main",
    "back_to_sources_button",
    "cancel_row",
    "change_order_button",
    "column_actions",
    "column_delete_button",
    "column_rename_button",
    "columns_button",
    "columns_cancel",
    "columns_menu",
    "edit_fields_only",
    "main_menu",
    "new_source_button",
    "new_source_cancel",
    "note_card",
    "note_delete_ask_button",
    "note_delete_button",
    "note_delete_confirm",
    "note_edit_menu_button",
    "note_photo_button",
    "note_source_back_button",
    "note_view_back_button",
    "note_wizard_step",
    "page_bounds",
    "page_count",
    "page_slice",
    "photo_cancel",
    "search_not_found",
    "search_results",
    "source_actions",
    "source_add_note_button",
    "source_all_notes_button",
    "source_back_to_manage_button",
    "source_delete_button",
    "source_delete_confirm",
    "source_delete_confirm_button",
    "source_notes_back",
    "source_rename_button",
    "sources",
    "sources_button",
    "sources_manage",
    "sync_button",
    "table_link",
    "to_main_row",
    "wizard_another_button",
    "wizard_done_button",
    "wizard_next_button",
]
