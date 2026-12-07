"""Слой данных заметок: сортировка, источники, ID, поиск, удаление и кэш."""

from __future__ import annotations

import pytest

from config import NOTES_HEADERS
from services.sheets import (
    COMMENT_HEADER,
    ID_HEADER,
    SOURCE_HEADER,
    TITLE_HEADER,
    Note,
    NoteRepository,
    SheetCache,
    column_letter,
    headers_of,
    note_sort_key,
    pad_row,
)
from tests.factories import note_row, repo_for, reset_sheet_cache, rows_by_header
from tests.fakes import FakeSheet

# --- Чистые функции ---


def test_column_letter() -> None:
    """Номер колонки -> буква Sheets (1 -> A, 27 -> AA)."""
    assert column_letter(1) == "A"
    assert column_letter(26) == "Z"
    assert column_letter(27) == "AA"


def test_pad_row_fills_short_rows() -> None:
    """Рваная строка добивается пустыми ячейками до ширины шапки."""
    assert pad_row(["a"], 3) == ["a", "", ""]
    assert pad_row(["a", "b", "c"], 2) == ["a", "b", "c"]


# --- Сортировка ---


def test_sort_orders_rows_by_source_then_title() -> None:
    """Сортировка: SOURCE, затем TITLE без регистра и пробелов по краям.

    Шапка всегда остаётся первой строкой; значения не переписываются —
    меняется только порядок строк. Физический порядок листа совпадает
    с `list_notes()`: ключ один — `(source.lower(), title.lower())`.
    """
    rows = [
        note_row("3", "twitter", "beta"),
        note_row("1", "Instagram", "Zulu"),
        note_row("2", "instagram", "alpha"),
        note_row("4", "Blog", "Gamma"),
        note_row("6", "  youtube  ", "  mango "),
        note_row("7", " Blog", " Zebra "),
        note_row("8", "blog ", "  apple"),
        note_row("9", "Blog", "Banana"),
        note_row("5", "  article", "  kiwi"),
    ]
    repo, sheet = repo_for(rows)

    repo.sort_notes()

    assert sheet.rows[0] == NOTES_HEADERS
    data = rows_by_header(sheet)
    ids = ["5", "8", "9", "4", "7", "2", "1", "3", "6"]
    assert [row[ID_HEADER] for row in data] == ids
    # Значения не переписываются — только порядок строк.
    assert [row[SOURCE_HEADER] for row in data] == [
        "  article",
        "blog ",
        "Blog",
        "Blog",
        " Blog",
        "instagram",
        "Instagram",
        "twitter",
        "  youtube  ",
    ]
    assert [note.note_id for note in repo.list_notes()] == ids


def test_short_rows_are_padded_to_header_width() -> None:
    """Рваная строка (нет правых ячеек) не ломает карточку и сортировку."""
    repo, sheet = repo_for([["1", "Blog", "Only name"]])
    sheet.rows.append(["2", "Blog", "Another"])

    repo.sort_notes()

    note = repo.get("2")
    assert note is not None and isinstance(repo, NoteRepository)
    assert note.values[-1] == ""


# --- Создание заметок ---


def test_create_adds_note_and_sorts() -> None:
    """Созданная заметка попадает в лист и встаёт по SOURCE/TITLE."""
    repo, sheet = repo_for([note_row("1", "YouTube", "Video")])

    note_id = repo.create("Blog", "Aaa")

    assert note_id
    data = rows_by_header(sheet)
    assert [row[SOURCE_HEADER] for row in data] == ["Blog", "YouTube"]
    created = repo.get(note_id)
    assert created is not None
    assert created.field(NOTES_HEADERS, TITLE_HEADER) == "Aaa"
    assert created.field(NOTES_HEADERS, SOURCE_HEADER) == "Blog"


def test_create_ids_are_unique() -> None:
    """Две подряд созданные заметки получают разные ID."""
    repo, _ = repo_for([])

    first = repo.create("Blog", "One")
    second = repo.create("Blog", "Two")

    assert first != second


# --- Источники ---


def test_list_sources_unique_sorted() -> None:
    """Источники уникальны и отсортированы без учёта регистра."""
    rows = [
        note_row("1", "YouTube", "b"),
        note_row("2", "blog", "c"),
        note_row("3", "Blog", "a"),
        note_row("4", "", "no source"),
    ]
    repo, _ = repo_for(rows)

    assert repo.list_sources() == ["blog", "YouTube"]


def test_list_by_source_sorted_by_title() -> None:
    """Заметки источника идут по TITLE без учёта регистра."""
    rows = [
        note_row("1", "Blog", "Zebra"),
        note_row("2", "Blog", "apple"),
        note_row("3", "YouTube", "Mango"),
    ]
    repo, _ = repo_for(rows)

    titles = [
        note.field(NOTES_HEADERS, TITLE_HEADER) for note in repo.list_by_source("blog")
    ]
    assert titles == ["apple", "Zebra"]


def test_list_notes_sorted_by_source_then_title() -> None:
    """Все заметки: сначала SOURCE, внутри — TITLE, без учёта регистра."""
    rows = [
        note_row("1", "YouTube", "apple"),
        note_row("2", "blog", "Zebra"),
        note_row("3", "Blog", "apple"),
        note_row("4", "Blog", "banana"),
        note_row("5", "article", "mango"),
    ]
    repo, _ = repo_for(rows)

    order = [(note.source, note.title) for note in repo.list_notes()]

    assert order == [
        ("article", "mango"),
        ("Blog", "apple"),
        ("Blog", "banana"),
        ("blog", "Zebra"),
        ("YouTube", "apple"),
    ]


def test_note_sort_key_ignores_case_and_spaces() -> None:
    """Ключ порядка — ((source, title)) без регистра и лишних пробелов."""
    row = note_row("1", "  Blog ", "  Hello  ")
    note = Note(2, row)

    assert note_sort_key(note) == ("blog", "hello")


def test_find_by_title_follows_source_title_order() -> None:
    """Совпадения поиска тоже упорядочены по SOURCE, затем TITLE."""
    rows = [
        note_row("1", "YouTube", "tea"),
        note_row("2", "Blog", "tea"),
        note_row("3", "Blog", "coffee"),
    ]
    repo, _ = repo_for(rows)

    assert [note.note_id for note in repo.find_by_title("e")] == ["3", "2", "1"]


@pytest.mark.parametrize(
    ("query", "expected_id"),
    [
        pytest.param("+1 (555) 010-20", "1", id="phone-separators"),
        pytest.param("@Alice_Example", "2", id="handle-prefix"),
        pytest.param("aliceexample", "2", id="handle-normalized"),
    ],
)
def test_find_by_title_or_contact_falls_back_to_contacts(
    query: str, expected_id: str
) -> None:
    """Поиск контактов нормализует телефоны и @handle, сохраняя порядок."""
    headers = [
        "ID",
        "SOURCE",
        "TITLE",
        "Phone number",
        "CONTACTS",
        "SCREEN",
    ]
    rows = [
        ["1", "Blog", "Older", "+1 (555) 010-20", "", "must-not-match"],
        ["2", "Blog", "Newer", "", "@Alice_Example", ""],
    ]
    repo, _ = repo_for(rows, headers=headers)

    assert [note.note_id for note in repo.find_by_title_or_contact(query)] == [
        expected_id
    ]


def test_find_by_title_or_contact_keeps_title_priority() -> None:
    """Совпадение TITLE имеет приоритет над совпадением контактной колонки."""
    headers = ["ID", "SOURCE", "TITLE", "CONTACT", "SCREEN"]
    rows = [
        ["1", "Blog", "Exact", "different", ""],
        ["2", "Blog", "Other", "Exact", ""],
    ]
    repo, _ = repo_for(rows, headers=headers)

    assert [note.note_id for note in repo.find_by_title_or_contact("Exact")] == ["1"]


@pytest.mark.parametrize(
    ("source", "title", "url", "expected_id"),
    [
        pytest.param("blog", "  Hello   World ", "", "1", id="title-normalization"),
        pytest.param(
            "Other",
            "Different title",
            "HTTPS://EXAMPLE.COM/article/",
            "2",
            id="url-normalization",
        ),
    ],
)
def test_find_duplicates_matches_normalized_title_or_url(
    source: str, title: str, url: str, expected_id: str
) -> None:
    """Дубли ищутся по нормализованному TITLE в источнике или URL по листу."""
    repo, _ = repo_for(
        [
            note_row("1", "Blog", "Hello World"),
            note_row("2", "Other", "Another", url="https://example.com/article"),
        ]
    )

    assert [note.note_id for note in repo.find_duplicates(source, title, url)] == [
        expected_id
    ]


def test_search_reuses_one_snapshot() -> None:
    """Поиск и отображение заголовков работают на одном снимке листа."""
    repo, sheet = repo_for(
        [["1", "Blog", "Old", "+1 (555) 010-20", "", ""]],
        headers=["ID", "SOURCE", "TITLE", "CONTACT", "SCREEN", "COMMENT"],
    )
    counting = _CountingSheet(sheet)
    repo._sheet = counting
    snapshot = repo.all_values()

    found = repo.find_by_title_or_contact("55501020", snapshot)
    headers = repo.headers(snapshot)

    assert [note.note_id for note in found] == ["1"]
    assert headers[3] == "CONTACT"
    assert counting.reads == 2  # один снимок: FakeSheet get + fallback get_all_values


def test_source_screen_data_reuses_one_snapshot() -> None:
    """Данные экрана источника (источники, заметки, шапка) читаются вместе."""
    repo, sheet = repo_for(
        [note_row("1", "Blog", "Post"), note_row("2", "Other", "Else")]
    )
    counting = _CountingSheet(sheet)
    repo._sheet = counting

    sources, notes, headers = repo.source_screen_data("Blog")

    assert sources == ["Blog", "Other"]
    assert [note.note_id for note in notes] == ["1"]
    assert headers == list(NOTES_HEADERS)
    assert counting.reads == 2  # один снимок: FakeSheet get + fallback get_all_values


def test_sheet_cache_tracks_and_logs_counters(caplog: pytest.LogCaptureFixture) -> None:
    """Счётчики фиксируют hit/miss, fallback 429, обновление и invalidation."""
    cache = SheetCache()
    sheet = FakeSheet(headers=list(NOTES_HEADERS), rows=[note_row("1", "Blog", "a")])
    setattr(sheet, "title", "Metrics")

    cache.get_values(sheet)
    cache.get_values(sheet)
    cache.drop_stale(sheet)

    def fail_read(_: object) -> list[list[str]]:
        raise RuntimeError("429 Quota exceeded")

    cache._read_sheet = fail_read  # type: ignore[method-assign]
    with caplog.at_level("INFO", logger="services.sheets"):
        cache.get_values(sheet)
        cache.invalidate()

    assert cache.stats() == {
        "hits": 1,
        "misses": 2,
        "stale_fallbacks": 1,
        "updates": 1,
        "invalidations": 2,
    }
    assert "cache stats" in caplog.text


def test_list_by_source_is_case_insensitive() -> None:
    """Регистр имени источника не мешает выборке."""
    repo, _ = repo_for([note_row("1", "Instagram", "x")])
    assert len(repo.list_by_source("INSTAGRAM")) == 1


def test_list_sources_with_counts() -> None:
    """(источник, количество) по алфавиту, регистр не плодит дубликаты."""
    rows = [
        note_row("1", "YouTube", "b"),
        note_row("2", "blog", "a"),
        note_row("3", "Blog", "c"),
        note_row("4", "", "no source"),
    ]
    repo, _ = repo_for(rows)

    assert repo.list_sources_with_counts() == [("blog", 2), ("YouTube", 1)]


# --- Поиск по названию ---


@pytest.mark.parametrize(
    ("query", "expected_ids"),
    [
        pytest.param("  yandex ", ["1"], id="exact-wins"),
        pytest.param("YAND", ["1", "2"], id="partial-fallback"),
        pytest.param("   ", [], id="empty-query"),
    ],
)
def test_find_by_title(query: str, expected_ids: list[str]) -> None:
    """Поиск по TITLE: точное совпадение приоритетнее частичного."""
    rows = [
        note_row("1", "Blog", "Yandex"),
        note_row("2", "Blog", "Yandex Zen"),
        note_row("3", "Blog", "FlexiTech"),
    ]
    repo, _ = repo_for(rows)

    found = repo.find_by_title(query)

    assert [note.note_id for note in found] == expected_ids


# --- Автозаполнение ID для ручных строк ---


@pytest.mark.parametrize(
    "titles",
    [
        pytest.param(["Manual"], id="single-row"),
        pytest.param(["First", "Second"], id="batch"),
    ],
)
def test_manual_rows_get_generated_ids(titles: list[str]) -> None:
    """Ручные строки (SOURCE/TITLE без ID) получают ID одним batch_update.

    ID записывается в колонку A каждой строки, читается через `repo`
    и виден в списке источника (путь чтения для кнопок).
    """
    repo, sheet = repo_for([["", "Blog", title, "", "", "", ""] for title in titles])

    notes = repo.list_notes()
    by_title = {note.title: note.note_id for note in notes}

    assert sorted(by_title) == sorted(titles)
    assert all(by_title[title] for title in titles)
    for index, title in enumerate(titles, start=1):
        generated = by_title[title]
        # ID записан в колонку A и читается через repo.
        assert sheet.rows[index][0] == generated
        assert repo.get(generated) is not None
    # Такой же список отдаёт и чтение по источнику.
    listed = repo.list_by_source("blog")
    assert sorted(note.note_id for note in listed) == sorted(by_title.values())
    assert all(
        note.note_id == sheet.rows[index][0] for index, note in enumerate(listed, 1)
    )


def test_ensure_missing_ids_handles_batch_update_error() -> None:
    """Ошибка сети в batch_update не роняет чтение карточки."""
    repo, sheet = repo_for([["", "Blog", "Manual", "", "", "", ""]])

    def failing_batch_update(data: list[object], **kwargs: object) -> None:
        raise RuntimeError("Simulated network error")

    setattr(sheet, "batch_update", failing_batch_update)

    notes = repo.list_notes()
    assert len(notes) == 1
    assert notes[0].note_id  # ID сгенерирован в памяти


def test_empty_row_gets_no_id() -> None:
    """Полностью пустая строка так и остаётся без ID."""
    repo, sheet = repo_for([["", "", "", "", "", "", ""]])

    assert repo.list_notes() == []
    assert sheet.rows[1][0] == ""


# --- Пустой источник-болванка ---


def test_blank_source_lifecycle() -> None:
    """Полный цикл болванки: создание, чтение, переименование, удаление.

    `add_source` создаёт строку с одним SOURCE (без ID и TITLE), она
    не считается заметкой, а `rename_source` и `delete_source` её
    находят и обрабатывают вместе с источником.
    """
    repo, sheet = repo_for([note_row("1", "Blog", "a")])

    # Создание: 0 заметок, строка без ID и TITLE.
    assert repo.add_source("Podcast") is True
    assert repo.list_sources_with_counts() == [("Blog", 1), ("Podcast", 0)]
    assert repo.list_sources() == ["Blog", "Podcast"]
    assert [note.note_id for note in repo.list_notes()] == ["1"]
    assert sheet.rows[2][:3] == ["", "Podcast", ""]

    # Чтение: болванка не попадает в списки заметок.
    assert [note.note_id for note in repo.list_by_source("Blog")] == ["1"]
    assert [note.note_id for note in repo.list_by_source("Podcast")] == []

    # Переименование: болванка переименовывается вместе с источником.
    assert repo.rename_source("podcast", "Radio") == 0
    assert repo.list_sources() == ["Blog", "Radio"]
    assert sheet.rows[2][1] == "Radio"

    # Удаление: болванка удаляется вместе с источником.
    assert repo.delete_source("Radio") == 0
    assert repo.list_sources() == ["Blog"]
    assert len(sheet.rows) == 2


def test_add_source_is_case_insensitive_and_idempotent() -> None:
    """Повторное добавление (в другом регистре) ничего не меняет."""
    repo, sheet = repo_for([note_row("1", "Blog", "a")])

    assert repo.add_source("blog") is False

    assert len(sheet.rows) == 2
    assert repo.list_sources_with_counts() == [("Blog", 1)]


def test_source_name_validation_rejects_empty_only() -> None:
    """Пустое имя не принимается, а ':' — обычный символ источника."""
    repo, _ = repo_for([note_row("1", "Blog", "a")])

    with pytest.raises(ValueError):
        repo.add_source("   ")
    with pytest.raises(ValueError):
        repo.rename_source("Blog", "   ")

    assert repo.add_source("Resepies: Breakfast") is True
    assert "Resepies: Breakfast" in repo.list_sources()
    assert repo.list_sources() == ["Blog", "Resepies: Breakfast"]


def test_rename_source_keeps_colon_in_name() -> None:
    """Переименование в имя с ':' сохраняется без обрезки."""
    repo, sheet = repo_for([note_row("1", "Blog", "a"), note_row("2", "Blog", "b")])

    assert repo.rename_source("Blog", "Resepies: Breakfast") == 2

    assert repo.list_sources_with_counts() == [("Resepies: Breakfast", 2)]
    assert all(
        row[SOURCE_HEADER] == "Resepies: Breakfast" for row in rows_by_header(sheet)
    )
    assert [note.note_id for note in repo.list_by_source("Resepies: Breakfast")] == [
        "1",
        "2",
    ]


def test_create_fills_blank_source_row() -> None:
    """create заполняет строку-болванку вместо добавления дубликата."""
    repo, sheet = repo_for([])
    repo.add_source("Podcast")

    note_id = repo.create("podcast", "First")

    assert len(sheet.rows) == 2  # шапка + одна строка
    assert sheet.rows[1][:3] == [note_id, "podcast", "First"]
    assert repo.list_sources_with_counts() == [("podcast", 1)]
    assert [note.note_id for note in repo.list_by_source("Podcast")] == [note_id]


# --- Переименование и удаление источника ---


def test_rename_source_changes_all_rows_and_resorts() -> None:
    """rename_source меняет SOURCE во всех строках и пересортировывает лист."""
    rows = [
        note_row("1", "Blog", "Zebra"),
        note_row("2", "blog", "apple"),
        note_row("3", "YouTube", "a"),
    ]
    repo, sheet = repo_for(rows)

    updated = repo.rename_source("BLOG", "Podcast")

    assert updated == 2
    data = rows_by_header(sheet)
    assert [row[SOURCE_HEADER] for row in data] == [
        "Podcast",
        "Podcast",
        "YouTube",
    ]
    assert [row[TITLE_HEADER] for row in data] == ["apple", "Zebra", "a"]
    assert repo.list_sources() == ["Podcast", "YouTube"]


def test_unknown_source_returns_zero() -> None:
    """Неизвестный источник: 0 изменённых заметок и 0 удалённых строк."""
    repo, sheet = repo_for([note_row("1", "Blog", "a")])

    assert repo.rename_source("Nowhere", "Else") == 0
    assert repo.delete_source("Nowhere") == 0
    assert len(sheet.rows) == 2
    assert rows_by_header(sheet)[0][SOURCE_HEADER] == "Blog"


def test_delete_source_removes_only_its_rows() -> None:
    """delete_source удаляет все строки источника и не съезжает на чужие."""
    rows = [
        note_row("1", "Blog", "a"),
        note_row("2", "YouTube", "b"),
        note_row("3", "blog", "c"),
        note_row("4", "YouTube", "d"),
    ]
    repo, sheet = repo_for(rows)

    deleted = repo.delete_source("BLOG")

    assert deleted == 2
    data = rows_by_header(sheet)
    assert [row[ID_HEADER] for row in data] == ["2", "4"]
    assert repo.list_sources() == ["YouTube"]


# --- Заметки: удаление и служебные строки ---


def test_delete_removes_row() -> None:
    """delete удаляет строку заметки, остальные остаются."""
    repo, sheet = repo_for([note_row("1", "Blog", "a"), note_row("2", "Blog", "b")])

    repo.delete("1")

    assert len(sheet.rows) == 2 and repo.get("1") is None  # шапка + одна заметка


def test_prompt_row_is_not_a_note() -> None:
    """Служебная строка AI_PROMT не считается заметкой."""
    repo, _ = repo_for([note_row("1", "Blog", "a"), ["", "", "AI_PROMT", "rules"]])
    assert [note.note_id for note in repo.list_notes()] == ["1"]


# --- Кэш: одиночные записи не заставляют читать лист заново ---


class _CountingSheet:
    """Обёртка над FakeSheet: считает широкие чтения листа."""

    def __init__(self, sheet: object) -> None:
        self._sheet = sheet
        self.reads = 0

    def __getattr__(self, name: str) -> object:
        return getattr(self._sheet, name)

    def get(self, range_name: str, value_render_option: str = "") -> list[list[str]]:
        self.reads += 1
        return self._sheet.get(range_name)

    def get_all_values(self) -> list[list[str]]:
        self.reads += 1
        return self._sheet.get_all_values()


def test_create_and_update_reuse_cached_snapshot() -> None:
    """``create`` и ``update_cell_at`` обновляют кэш без повторного чтения."""
    repo, sheet = repo_for([note_row("1", "Blog", "Post")])
    counting = _CountingSheet(sheet)
    repo._sheet = counting

    note_id = repo.create("Blog", "Fresh")
    reads_after_create = counting.reads

    note = repo.get(note_id)
    assert note is not None
    assert note.value(3) == "Fresh"
    assert repo.headers() == list(NOTES_HEADERS)
    assert counting.reads == reads_after_create

    row_index = repo.find_row(note_id)
    assert row_index is not None
    comment_col = NOTES_HEADERS.index(COMMENT_HEADER) + 1
    repo.update_cell_at(row_index, comment_col, "After edit")

    updated = repo.get(note_id)
    assert updated is not None
    assert updated.value(comment_col) == "After edit"
    assert repo.headers() == list(NOTES_HEADERS)
    assert counting.reads == reads_after_create


# --- Устаревший снимок в кэше: locate дочитывает лист ---


def test_locate_rereads_sheet_when_cached_snapshot_is_stale() -> None:
    """ID нет в кэше, но есть в листе — locate сбрасывает кэш и находит его."""
    repo, sheet = repo_for([note_row("1", "Blog", "Post")])
    # Кэш уже заполнен снимком без новой строки (имитация задержки репликации)
    assert repo.headers() == list(NOTES_HEADERS)
    sheet.rows.append(note_row("2", "Blog", "Fresh"))

    found = repo.locate("2")

    assert found is not None
    row_index, note = found
    assert note.field(NOTES_HEADERS, TITLE_HEADER) == "Fresh"
    assert sheet.rows[row_index - 1][0] == "2"
    # Повторное чтение уже с кэшем: второго запроса к листу нет
    assert repo.get("2") is not None


def test_locate_rereads_sheet_when_id_appears_in_new_sheet_object() -> None:
    """
    gspread пересоздал объект листа: ключ кэша стабилен (по title).

    Снимок старого объекта листа не должен прятать заметку, созданную
    через новый объект того же листа.
    """
    reset_sheet_cache()
    sheet = FakeSheet(headers=list(NOTES_HEADERS), rows=[note_row("1", "Blog", "a")])
    setattr(sheet, "title", "Notes_1")
    repo, _ = repo_for([], user_id=1)
    repo._sheet = sheet
    assert [note.note_id for note in repo.list_notes()] == ["1"]

    recreated = FakeSheet(headers=list(NOTES_HEADERS), rows=sheet.rows)
    setattr(recreated, "title", "Notes_1")
    fresh = NoteRepository(user_id=1, sheet=recreated)

    assert [note.note_id for note in fresh.list_notes()] == ["1"]


def test_persist_sorted_updates_sheet_and_cache() -> None:
    """``replace_rows`` пишет готовый снимок в лист и обновляет кэш.

    Публичный вход для пакетных правок (черновик ✨ AI Note): вызывающий код
    присылает уже готовый порядок, сервис не пересортировывает его.
    """
    repo, sheet = repo_for([])
    headers = list(NOTES_HEADERS)
    repo.replace_rows([headers, note_row("2", "Blog", "a"), note_row("1", "X", "b")])
    assert [row[0] for row in sheet.rows[1:]] == ["2", "1"]
    assert repo.get("2") is not None


def test_append_note_fills_draft_fields_in_cached_snapshot() -> None:
    """✨ AI Note: ``_append_note`` пишет поля черновика без чтения листа.

    ``create`` записал строку и положил снимок в кэш; ``_append_note`` правит
    копию этого снимка и пишет обратно через ``replace_rows``.
    """
    import handlers.ai_note_handler
    from services.ai_parser import AiNoteDraft

    repo, sheet = repo_for([note_row("1", "Blog", "Old")])
    setattr(sheet, "title", "Notes_1")
    counting = _CountingSheet(sheet)
    repo._sheet = counting
    draft = AiNoteDraft(source="Blog", title="Fresh", fields={"DESCRIPTION": "From AI"})

    note_id = handlers.ai_note_handler._append_note(repo, draft)

    assert note_id and note_id != "1"
    headers = headers_of(repo.all_values())
    note = repo.get(note_id)
    assert note is not None
    assert note.title == "Fresh"
    assert note.field(headers, "DESCRIPTION") == "From AI"
    assert [row[2] for row in sheet.rows[1:]].count("Fresh") == 1


def test_add_source_updates_cache_without_redundant_reads() -> None:
    """add_source не делает лишних чтений листа перед сортировкой."""
    repo, sheet = repo_for([note_row("1", "Blog", "Post")])
    setattr(sheet, "title", "Notes_1")
    counting = _CountingSheet(sheet)
    repo._sheet = counting

    assert repo.add_source("Podcast") is True
    assert counting.reads == 2  # холодный кэш: ровно 1 чтение
    assert "Podcast" in repo.list_sources()

    assert repo.add_source("Radio") is True
    assert counting.reads == 2  # тёплый кэш: 0 дополнительных чтений
    assert "Radio" in repo.list_sources()
