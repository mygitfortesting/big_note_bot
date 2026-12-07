"""Фабрики тестовых данных: заметки, репозитории на FakeSheet, карточки."""

from __future__ import annotations

from typing import Sequence

from services.sheets import (
    ColumnService,
    NoteRepository,
    invalidate_cache,
    reset_cache_for_tests,
)
from tests.fakes import FakeSheet, make_sheet


def note_row(
    note_id: str,
    source: str,
    title: str,
    description: str = "",
    url: str = "",
    screen: str = "",
    comment: str = "",
    status: str = "",
) -> list[str]:
    """Строка заметки в порядке базовой шапки (ID, SOURCE, TITLE, ...,
    STATUS, COMMENT)."""
    return [note_id, source, title, description, url, screen, status, comment]


def sheet_with_notes(
    rows: Sequence[Sequence[str]],
    headers: Sequence[str] | None = None,
) -> FakeSheet:
    """FakeSheet с базовой (или переданной) шапкой и строками заметок."""
    if headers is not None:
        return FakeSheet(headers=list(headers), rows=[list(r) for r in rows])
    return make_sheet([list(row) for row in rows])


def repo_for(
    rows: Sequence[Sequence[str]] = (),
    user_id: int = 1,
    headers: Sequence[str] | None = None,
) -> tuple[NoteRepository, FakeSheet]:
    """
    Репозиторий поверх готового FakeSheet (dependency injection вместо сети).

    Кэш сбрасывается, чтобы тесты не видели данные друг друга.
    """
    sheet = sheet_with_notes(rows, headers)
    invalidate_cache()
    return NoteRepository(user_id=user_id, sheet=sheet), sheet


def columns_for(
    rows: Sequence[Sequence[str]] = (),
    user_id: int = 1,
    headers: Sequence[str] | None = None,
) -> tuple[ColumnService, FakeSheet]:
    """Сервис колонок поверх FakeSheet (шапка в первой строке)."""
    sheet = sheet_with_notes(rows, headers)
    invalidate_cache()
    return ColumnService(user_id=user_id, sheet=sheet), sheet


def reset_sheet_cache() -> None:
    """Полный сброс кэша листов (снимки листов без стабильного ключа)."""
    reset_cache_for_tests()


def rows_by_header(sheet: FakeSheet) -> list[dict[str, str]]:
    """Строки данных в виде словарей «колонка -> значение» (удобно сравнивать)."""
    if not sheet.rows:
        return []
    headers = sheet.rows[0]
    return [
        {
            header: (row[index] if index < len(row) else "")
            for index, header in enumerate(headers)
        }
        for row in sheet.rows[1:]
    ]
