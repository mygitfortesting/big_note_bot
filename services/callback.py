"""
Единый реестр идентификаторов команд и инлайн-кнопок (callback_data).

Имена собираются ТОЛЬКО отсюда: опечатка в хендлере или клавиатуре
невозможна, потому что и там и там используется одна константа.
Параметрические кнопки кодируются ``<prefix>:<payload>`` и разбираются
статическими методами ``Cb``. Двоеточие в именах источников разрешено,
поэтому источник всегда едет в хвосте ``prefix:<note_id>:<source>``
и разбирается через ``split(":", maxsplit)`` — без обрезки имени.
"""

from __future__ import annotations

from dataclasses import dataclass

__all__ = ["Cmd", "Cb"]


class Cmd:
    """Имена слэш-команд бота (без ведущего слэша): /start, /help, ..."""

    START = "start"
    HELP = "help"
    ADD_NOTE = "add_note"
    ADD_SOURCE = "add_source"
    AI_NOTE = "ai_note"
    TABLE = "table"
    REFRESH = "refresh"


@dataclass(frozen=True)
class NoteRef:
    """Разобранная параметрическая кнопка заметки."""

    note_id: str
    source: str = ""


class Cb:
    """Константы callback_data и сборщики с параметрами."""

    # --- Навигация и главные разделы ---
    #: «🏠 Main menu» — возврат в главное меню из любого раздела.
    TO_MAIN = "to_main"
    CANCEL_INPUT = "cancel_input"
    #: «📋 Columns» — управление колонками листа.
    MENU_COLUMNS = "menu_columns"
    #: «🗂 Sources» — управление источниками (переименование/удаление).
    MENU_SOURCES = "menu_sources"
    #: «🔄 Sync» — то же, что /refresh: кэш сбрасывается, лист читается заново.
    SYNC = "sync"

    # --- Источники ---
    #: «➕ Add note»: выбор источника из списка или «Новый источник».
    NOTE_ADD = "note_add"
    #: «🗂 Add source» / «🆕 New source»: ввод имени нового источника.
    SRC_ADD = "src_add"
    #: Параметрические кнопки управления источниками (номер в списке).
    SRC_MANAGE = "src_manage"
    SRC_RENAME = "src_rename"
    SRC_DEL = "src_del"
    SRC_DEL_CONFIRM = "src_del_confirm"
    SRC_SHOW_NOTES = "src_show_notes"
    SRC_NEW_NOTE = "src_new_note"
    #: «📖 Show all notes»: все заметки источника с полным содержанием.
    SRC_ALL_NOTES = "src_all"
    #: Страница списка заметок источника (``src_page:<index>:<page>``).
    SRC_PAGE = "src_page"
    SRC_STATUS_FILTER = "src_status"

    # --- Мастер заполнения новой заметки ---
    #: «⏭ Next» — следующая колонка мастера (``wiz_next:<note_id>``).
    WIZARD_NEXT = "wiz_next"
    #: «✅ Done» — закончить мастер (``wiz_done:<note_id>``).
    WIZARD_DONE = "wiz_done"
    #: «➕ Add another note» — ещё одна заметка (``wiz_another:<note_id>``).
    WIZARD_ANOTHER = "wiz_another"
    #: Статус на шаге STATUS (``wiz_status:<note_id>:<status>``).
    WIZARD_STATUS = "wiz_status"
    #: «Empty» — оставить STATUS пустым (``wiz_status_empty:<note_id>``).
    WIZARD_STATUS_EMPTY = "wiz_status_empty"

    # --- ✨ AI Note: черновик из текста/ссылки/фото ---
    #: «✨ AI Note» — вход в сценарий (ждём текст, ссылку или фото).
    AI_NOTE = "ai_note"
    #: «✅ Save» — создать заметку из разобранного черновика.
    AI_SAVE = "ai_save"
    #: «🗂 Change source» — список источников для черновика.
    AI_SOURCE = "ai_source"
    #: «✏️ Edit title» — свой заголовок до сохранения.
    AI_TITLE = "ai_title"

    # --- Кнопки с параметрами ---
    SRC_SELECT = "src_select"
    SRC_NOTES = "src_notes"
    NOTE_VIEW = "note_view"
    NOTE_EDIT_MENU = "note_edit_menu"
    NOTE_EDIT_CELL = "note_edit_cell"
    NOTE_PHOTO = "note_photo"
    #: Навигация к соседним заметкам источника (в callback только note_id).
    NOTE_PREV = "note_prev"
    NOTE_NEXT = "note_next"
    NOTE_STATUS = "note_status"
    NOTE_STATUS_CLEAR = "note_status_clear"
    #: «⬅️ Back» из карточки: возврат к списку заметок источника по ``note_id``
    #: (имя источника в callback_data не передаётся — в нём может быть ``:``).
    NOTE_BACK = "note_back"
    NOTE_DEL_ASK = "note_del_ask"
    NOTE_DEL = "note_del"
    COL_ADD = "col_add"
    COL_DEL = "col_del"
    COL_RENAME = "col_rename"
    #: Открыть меню колонки по её номеру в списке (0-based).
    COL_VIEW = "col_view"
    #: «🔢 Change order»: ввод нового порядка колонок цифрами.
    COL_REORDER = "col_reorder"

    _SEP = ":"

    @classmethod
    def _join(cls, prefix: str, *parts: object) -> str:
        """Собирает callback_data ``prefix:part1:part2``.

        Части не кодируются: ``:`` в имени источника должно доехать
        до хендлера в целости, поэтому разбор идёт с ``maxsplit``.
        """
        return cls._SEP.join([prefix, *[str(part) for part in parts]])

    @classmethod
    def _split(
        cls, data: str, prefix: str, maxsplit: int = -1
    ) -> tuple[str, ...] | None:
        """Возвращает хвост callback_data, если он начинается с ``prefix:``.

        ``maxsplit`` ограничивает число разбиений справа: для
        ``prefix:<note_id>:<source>`` достаточно двух, и двоеточия внутри
        имени источника остаются частью последней части.
        """
        marker = prefix + cls._SEP
        if not data.startswith(marker):
            return None
        return tuple(data[len(marker) :].split(cls._SEP, maxsplit))

    @classmethod
    def _parse_pair(cls, data: str, prefix: str) -> tuple[str, str] | None:
        """Два непустых значения из callback ``prefix:<first>:<second>``."""
        parts = cls._split(data, prefix, 1)
        if not parts or len(parts) < 2 or not parts[0] or not parts[1]:
            return None
        return parts[0], parts[1]

    @classmethod
    def _parse_index(cls, data: str, prefix: str) -> int | None:
        """Целочисленный индекс из callback ``prefix:<index>``."""
        parts = cls._split(data, prefix)
        if not parts or not parts[0].isdigit():
            return None
        return int(parts[0])

    # --- Источники ---

    @classmethod
    def src_select(cls, source: str) -> str:
        """Выбрать существующий источник (для новой заметки)."""
        return cls._join(cls.SRC_SELECT, source)

    @classmethod
    def src_notes(cls, source: str) -> str:
        """Открыть список заметок источника."""
        return cls._join(cls.SRC_NOTES, source)

    @classmethod
    def parse_source(cls, data: str, prefix: str) -> str | None:
        """Источник из callback ``prefix:<source>``."""
        parts = cls._split(data, prefix)
        if not parts or not "".join(parts):
            return None
        return cls._SEP.join(parts)

    # --- Управление источниками (номер в списке, а не имя) ---

    @classmethod
    def src_manage(cls, index: int) -> str:
        """Открыть управление источником с номером ``index`` (0-based)."""
        return cls._join(cls.SRC_MANAGE, index)

    @classmethod
    def src_rename(cls, index: int) -> str:
        """Переименовать источник с номером ``index`` (0-based)."""
        return cls._join(cls.SRC_RENAME, index)

    @classmethod
    def src_del(cls, index: int) -> str:
        """Спросить подтверждение удаления источника ``index`` (0-based)."""
        return cls._join(cls.SRC_DEL, index)

    @classmethod
    def src_del_confirm(cls, index: int) -> str:
        """Подтверждённое удаление источника ``index`` (0-based)."""
        return cls._join(cls.SRC_DEL_CONFIRM, index)

    @classmethod
    def src_show_notes(cls, index: int) -> str:
        """Открыть список заметок источника ``index`` (0-based)."""
        return cls._join(cls.SRC_SHOW_NOTES, index)

    @classmethod
    def src_new_note(cls, index: int) -> str:
        """Сразу создать заметку для источника ``index`` (0-based)."""
        return cls._join(cls.SRC_NEW_NOTE, index)

    @classmethod
    def src_all_notes(cls, index: int) -> str:
        """Все заметки источника ``index`` (0-based) с полным содержанием."""
        return cls._join(cls.SRC_ALL_NOTES, index)

    @classmethod
    def src_page(cls, index: int, page: int, mode: str = "m") -> str:
        """Страница ``page`` (0-based) списка заметок источника ``index``.

        ``mode`` — какой экран перерисовывать: ``m`` — экран источника,
        ``a`` — «📖 Show all notes» с полным содержимым заметок.
        """
        return cls._join(cls.SRC_PAGE, index, page, mode)

    @classmethod
    def src_status_filter(cls, index: int, status: str) -> str:
        """Фильтр источника по номеру, без имени источника в callback_data."""
        return cls._join(cls.SRC_STATUS_FILTER, index, status)

    @classmethod
    def parse_source_status_filter(cls, data: str) -> tuple[int, str] | None:
        """(номер источника, slug статуса) из ``src_status:<index>:<status>``."""
        parts = cls._split(data, cls.SRC_STATUS_FILTER)
        if not parts or len(parts) < 2 or not parts[0].isdigit() or not parts[1]:
            return None
        return int(parts[0]), parts[1]

    @classmethod
    def parse_source_index(cls, data: str, prefix: str) -> int | None:
        """Номер источника (0-based) из callback ``prefix:<index>``."""
        return cls._parse_index(data, prefix)

    @classmethod
    def parse_source_page(cls, data: str, prefix: str) -> tuple[int, int, str] | None:
        """(источник, страница, режим) из ``prefix:<index>:<page>:<mode>``."""
        parts = cls._split(data, prefix)
        if not parts or len(parts) < 2:
            return None
        index_raw, page_raw = parts[0], parts[1]
        if not index_raw.isdigit() or not page_raw.isdigit():
            return None
        mode = parts[2] if len(parts) > 2 and parts[2] else "m"
        return int(index_raw), int(page_raw), mode

    # --- ✨ AI Note ---

    @classmethod
    def ai_source(cls, index: int) -> str:
        """Выбрать для черновика источник с номером ``index`` (0-based)."""
        return cls._join(cls.AI_SOURCE, index)

    # --- Заметки ---

    @classmethod
    def note_view(cls, note_id: str, source: str = "") -> str:
        """Карточка заметки (источник нужен для возврата к его списку)."""
        return cls._join(cls.NOTE_VIEW, note_id, source)

    @classmethod
    def note_edit_menu(cls, note_id: str) -> str:
        """Меню выбора колонки для правки."""
        return cls._join(cls.NOTE_EDIT_MENU, note_id)

    @classmethod
    def note_edit_cell(cls, note_id: str, col_index: int) -> str:
        """Редактирование конкретной колонки заметки."""
        return cls._join(cls.NOTE_EDIT_CELL, note_id, col_index)

    @classmethod
    def note_photo(cls, note_id: str) -> str:
        """Прикрепить/заменить скриншот заметки."""
        return cls._join(cls.NOTE_PHOTO, note_id)

    @classmethod
    def note_prev(cls, note_id: str) -> str:
        """Перейти к предыдущей заметке источника по ``note_id``."""
        return cls._join(cls.NOTE_PREV, note_id)

    @classmethod
    def note_next(cls, note_id: str) -> str:
        """Перейти к следующей заметке источника по ``note_id``."""
        return cls._join(cls.NOTE_NEXT, note_id)

    @classmethod
    def note_status(cls, note_id: str, status: str) -> str:
        """Установить статус заметки; параметр — короткое имя статуса."""
        return cls._join(cls.NOTE_STATUS, note_id, status)

    @classmethod
    def note_status_clear(cls, note_id: str) -> str:
        """Сбросить статус заметки."""
        return cls._join(cls.NOTE_STATUS_CLEAR, note_id)

    @classmethod
    def parse_note_status(cls, data: str) -> tuple[str, str] | None:
        """(note_id, status) из ``note_status:<note_id>:<status>``."""
        return cls._parse_pair(data, cls.NOTE_STATUS)

    @classmethod
    def note_back(cls, note_id: str) -> str:
        """Возврат к списку заметок источника (источник ищется по ``note_id``)."""
        return cls._join(cls.NOTE_BACK, note_id)

    @classmethod
    def note_del_ask(cls, note_id: str) -> str:
        """Запросить подтверждение удаления заметки."""
        return cls._join(cls.NOTE_DEL_ASK, note_id)

    @classmethod
    def note_del(cls, note_id: str) -> str:
        """Удалить заметку."""
        return cls._join(cls.NOTE_DEL, note_id)

    @classmethod
    def parse_note(cls, data: str, prefix: str) -> NoteRef | None:
        """Разбирает ``prefix:<note_id>[:<tail>]``.

        ``maxsplit=1``: ``tail`` (источник) может сам содержать ``:``
        (``Resepies: Breakfast``) и должен остаться целым.
        """
        parts = cls._split(data, prefix, 1)
        if not parts or not parts[0]:
            return None
        tail = parts[1] if len(parts) > 1 else ""
        return NoteRef(note_id=parts[0], source=tail)

    @classmethod
    def parse_note_cell(cls, data: str) -> tuple[str, int] | None:
        """Разбирает callback правки ячейки: (note_id, номер колонки)."""
        parts = cls._split(data, cls.NOTE_EDIT_CELL)
        if not parts or len(parts) < 2:
            return None
        note_id, col_raw = parts[0], parts[1]
        if not note_id or not col_raw.isdigit():
            return None
        return note_id, int(col_raw)

    # --- Мастер заполнения новой заметки ---
    # ``note_id`` в callback_data — 8 символов, поэтому кнопки мастера
    # срабатывают даже после рестарта сервера (MemoryStorage пуст).

    @classmethod
    def wizard_next(cls, note_id: str) -> str:
        """«⏭ Next» — следующая колонка мастера для заметки ``note_id``."""
        return cls._join(cls.WIZARD_NEXT, note_id)

    @classmethod
    def wizard_done(cls, note_id: str) -> str:
        """«✅ Done» — закончить мастер заметки ``note_id``."""
        return cls._join(cls.WIZARD_DONE, note_id)

    @classmethod
    def wizard_another(cls, note_id: str) -> str:
        """«➕ Add another note» — ещё заметка в источник заметки ``note_id``."""
        return cls._join(cls.WIZARD_ANOTHER, note_id)

    @classmethod
    def wizard_status(cls, note_id: str, status: str) -> str:
        """Шаг STATUS мастера: выбрать статус (короткое имя) для ``note_id``."""
        return cls._join(cls.WIZARD_STATUS, note_id, status)

    @classmethod
    def wizard_status_empty(cls, note_id: str) -> str:
        """Шаг STATUS мастера: «Empty» — оставить статус пустым."""
        return cls._join(cls.WIZARD_STATUS_EMPTY, note_id)

    @classmethod
    def parse_wizard_status(cls, data: str) -> tuple[str, str] | None:
        """(note_id, статус) из ``wiz_status:<note_id>:<status>``."""
        return cls._parse_pair(data, cls.WIZARD_STATUS)

    @classmethod
    def parse_wizard_note_id(cls, data: str, prefix: str) -> str | None:
        """``note_id`` из callback ``prefix:<note_id>`` (None, если нет)."""
        parts = cls._split(data, prefix)
        if not parts or not parts[0]:
            return None
        return parts[0]

    # --- Колонки ---

    @classmethod
    def col_view(cls, position: int) -> str:
        """Меню колонки с номером ``position`` в списке (0-based)."""
        return cls._join(cls.COL_VIEW, position)

    @classmethod
    def col_del(cls, col_index: int) -> str:
        """Удалить пользовательскую колонку."""
        return cls._join(cls.COL_DEL, col_index)

    @classmethod
    def col_rename(cls, col_index: int) -> str:
        """Переименовать пользовательскую колонку."""
        return cls._join(cls.COL_RENAME, col_index)

    @classmethod
    def parse_col(cls, data: str, prefix: str) -> int | None:
        """Номер колонки из callback ``prefix:<col>``."""
        return cls._parse_index(data, prefix)
