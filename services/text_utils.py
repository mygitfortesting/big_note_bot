"""
Чистые функции форматирования текста для Telegram.

Ничего не знают ни про сеть, ни про aiogram — поэтому их легко тестировать
(см. tests/test_notes.py). Всё, что связано с отправкой сообщений, —
в telegram_io.py.
"""

from __future__ import annotations

import html
import re
from collections.abc import Sequence

from services import buttons
from services.sheets import (
    ID_HEADER,
    SCREEN_HEADER,
    normalize_status,
    status_column_index,
    status_icon,
)

#: Лимит текста одного сообщения Telegram.
MESSAGE_LIMIT = 4096
#: Служебные колонки, которые НЕ выводятся в карточке заметки.
_HIDDEN_CARD_HEADERS = {ID_HEADER, SCREEN_HEADER}
#: Значения, которыми ячейка считается пустой (``Empty`` — тот же сброс).
_EMPTY_VALUES = {"", "—", "-", "empty"}

CARD_BLOCK_SEPARATOR = "\n\n"
_TAG_RE = re.compile(r"<[^>]+>")


def escape_html(text: str) -> str:
    """
    Экранирует пользовательские данные для parse_mode="HTML".
    Без этого символы < > & из таблицы ломают разметку Telegram
    (например, «<b>» без закрывающего тега -> Bad Request: can't parse entities).
    """
    return html.escape(str(text), quote=False)


def plain_text(text: str, limit: int = 3000) -> str:
    """Текст без HTML-разметки — запасной вариант, если HTML не принят Telegram."""
    stripped = _TAG_RE.sub("", text or "")
    return html.unescape(stripped)[:limit]


def code_list(items: Sequence[str], separator: str = ", ") -> str:
    """
    Элементы списка через запятую, каждый в ``<code>`` и с экранированием.

    Общий формат для списков источников (подсказка при правке SOURCE и экран
    ➕ Add source): имя копируется тапом, а ``<``/``>`` из таблицы не ломают
    разметку.
    """
    return separator.join(f"<code>{escape_html(item)}</code>" for item in items)


def split_messages(text: str, limit: int = MESSAGE_LIMIT) -> list[str]:
    """
    Делит длинный текст на части не длиннее ``limit`` по границам строк.

    Telegram не примет сообщение длиннее 4096 символов, поэтому длинные
    списки заметок и многострочные карточки отправляются частями
    (``telegram_io.send_parts``). Строка, которая сама длиннее лимита,
    режется жёстко — иначе цикл не завершится.
    """
    text = text or ""
    if len(text) <= limit:
        return [text] if text else []
    parts: list[str] = []
    current = ""
    for line in text.splitlines(keepends=True):
        while len(line) > limit:
            if current:
                parts.append(current)
                current = ""
            parts.append(line[:limit])
            line = line[limit:]
        if len(current) + len(line) > limit:
            parts.append(current)
            current = line
        else:
            current += line
    if current:
        parts.append(current)
    return parts


def _numbered_lines(
    items: Sequence[str], start: int = 1, icons: Sequence[str] = ()
) -> list[str]:
    """Строки нумерованного списка ``1. <code>...</code>`` без сетевых вызовов.

    Общий формат для экрана источника, «📖 Show all notes», «📋 Columns»
    и списка порядка колонок: имя заметки/колонки копируется тапом.
    ``icons`` — значки статуса по позициям: они добавляются перед ``<code>``
    (пустой значок строку не меняет).
    """
    lines = []
    for offset, name in enumerate(items):
        position = start + offset
        icon = icons[offset] if offset < len(icons) else ""
        prefix = f"{position}. {icon} " if icon else f"{position}. "
        lines.append(f"{prefix}<code>{escape_html(name)}</code>")
    return lines


def _is_filled(value: str | None) -> bool:
    """Заполнена ли ячейка (не пустая строка, не прочерк, не пробелы)."""
    return (value or "").strip() not in _EMPTY_VALUES


def note_status_value(headers: Sequence[str], values: Sequence[str]) -> str:
    """Канонический статус заметки или пустая строка."""
    index = status_column_index(headers)
    if index is None or index > len(values):
        return ""
    return normalize_status(values[index - 1])


def note_status_icon(headers: Sequence[str], values: Sequence[str]) -> str:
    """Значок статуса заметки или пустая строка."""
    return status_icon(note_status_value(headers, values))


def matches_status(headers: Sequence[str], values: Sequence[str], wanted: str) -> bool:
    """Нужно ли показывать заметку при фильтре ``wanted``.

    ``wanted`` — канонический статус (``Plan``, ``In progress``, ...) или
    пустая строка / ``All`` для «без фильтра». Сравнение идёт с
    нормализованным значением ячейки: регистр и лишние пробелы не важны,
    а ``Empty``/прочерки в выбранный статус не попадают.
    """
    wanted_status = normalize_status(wanted)
    if not wanted_status:
        return True
    return note_status_value(headers, values) == wanted_status


#: «Пустая» строка фиксированной ширины: символы Брайля Telegram считает
#: шириной, поэтому пузырь не сжимается и ряд из двух кнопок не обрезается.
WIDTH_SPACER = "\u2800" * 26
#: Минимальная ширина пузыря с кнопками (длина WIDTH_SPACER).
MIN_BUBBLE_WIDTH = len(WIDTH_SPACER)


def _max_line_width(text: str) -> int:
    """Самая длинная строка текста без HTML-тегов (ширина пузыря)."""
    plain = _TAG_RE.sub("", text or "")
    lines = [line.rstrip() for line in plain.splitlines()]
    return max((len(line) for line in lines), default=0)


def with_min_width(text: str, min_width: int = MIN_BUBBLE_WIDTH) -> str:
    """
    Добивает короткий экран с кнопками до минимальной ширины пузыря.

    Если текст и так не уже распорки, он возвращается без изменений;
    перед распоркой всегда ровно один перевод строки (``\n``), без
    лишней пустой строки внизу сообщения.
    """
    target = (text or "").rstrip("\n")
    if target.endswith(WIDTH_SPACER):
        target = target[: -len(WIDTH_SPACER)].rstrip("\n")
    if _max_line_width(target) >= min_width:
        return target
    return f"{target}\n{WIDTH_SPACER}"


def note_card_lines(
    headers: Sequence[str],
    values: Sequence[str],
    title: str | None = None,
    spacer: bool = True,
) -> list[str]:
    """
    Строки карточки заметки: ТОЛЬКО заполненные колонки.

    Пустые ячейки пропускаются, поэтому у каждого источника в карточке видны
    лишь его релевантные поля. Служебные ``ID`` и ``SCREEN`` не выводятся
    (ID нужен для кнопок, а скриншот отправляется отдельным фото).

    Возвращает список блоков с HTML-разметкой; хендлер склеивает их через
    пустую строку (``"\n\n"``), чтобы поля карточки не слипались. Если
    ``spacer`` включён, последний элемент — отступ из символов Брайля:
    он держит ширину пузыря (в длинном списке заметок он не нужен).
    """
    lines: list[str] = []
    status_index = status_column_index(headers)
    status_value = note_status_value(headers, values)
    if status_value:
        lines.append(
            buttons.STATUS_CARD_LABEL.format(
                icon=status_icon(status_value), status=escape_html(status_value)
            )
        )
    for index, header in enumerate(headers):
        if header.strip().upper() in _HIDDEN_CARD_HEADERS | {"STATUS"}:
            continue
        value = values[index] if index < len(values) else ""
        if not _is_filled(value):
            continue
        label = escape_html(header)
        content = escape_html(value.strip())
        lines.append(f"<b>{label}:</b> {content}")
    if title:
        title_line = f"<b>{escape_html(title)}</b>"
        lines.insert(1 if status_index is not None and status_value else 0, title_line)
    # Отступ отдельным блоком: не склеивается с последним полем карточки.
    if spacer:
        lines.append(WIDTH_SPACER)
    return lines


def note_card_text(
    headers: Sequence[str],
    values: Sequence[str],
    title: str | None = None,
) -> str:
    """Готовая карточка: блоки через пустую строку, в конце — отступ."""
    return CARD_BLOCK_SEPARATOR.join(note_card_lines(headers, values, title))


#: Визуальный разделитель между заметками в длинном списке.
NOTE_SEPARATOR = "\n━━━━━━━━━━\n"


def notes_digest_text(
    source: str,
    count: int,
    cards: Sequence[str],
    start: int = 1,
    status_icons: Sequence[str] = (),
) -> str:
    """
    Полный текст всех заметок источника.

    ``cards`` — уже готовые карточки (только заполненные поля, без ID/SCREEN
    и без пустых распорок) в порядке вывода; они разделяются видимой чертой,
    перед каждой карточкой — её порядковый номер. ``start`` — сквозной номер
    первой карточки: на второй странице список начинается с 41.
    """
    head = f"📂 <b>{escape_html(source)}</b> — {count} note(s):"
    if not cards:
        return with_min_width(head)
    numbered = []
    for offset, card in enumerate(cards):
        index = start + offset
        icon = status_icons[offset] if offset < len(status_icons) else ""
        status_suffix = f" {icon}" if icon else ""
        numbered.append(f"<b>{index}.</b>{status_suffix}\n{card}")
    return head + NOTE_SEPARATOR + NOTE_SEPARATOR.join(numbered)
