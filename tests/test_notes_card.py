"""Карточка заметки: поля, правка, скриншот, удаление и поиск по TITLE."""

from __future__ import annotations

import asyncio

import pytest

from config import NOTES_HEADERS
from handlers import notes_handler, sources_handler
from handlers.notes_handler import NoteContext
from services import buttons, keyboards
from services.callback import Cb
from services.sheets import (
    COMMENT_HEADER,
    SCREEN_HEADER,
    SOURCE_HEADER,
    STATUS_HEADER,
    TITLE_HEADER,
    Note,
    normalize_status,
    status_icon,
)
from services.telegram_io import _is_quota_error
from services.text_utils import (
    MIN_BUBBLE_WIDTH,
    WIDTH_SPACER,
    note_card_lines,
    plain_text,
    split_messages,
    with_min_width,
)
from tests.conftest import UseRepo, callback, flat, message
from tests.factories import note_row, repo_for, rows_by_header
from tests.fakes import FakeMessage, FakeState


def _make_context(headers: list[str] | None = None, **fields: str) -> NoteContext:
    """``NoteContext`` из значений по именам колонок (а не позициями)."""
    names = list(headers) if headers is not None else list(NOTES_HEADERS)
    values = [fields.get(name, "") for name in names]
    return NoteContext(
        note=Note(2, values),
        headers=names,
        source=fields.get(SOURCE_HEADER, ""),
    )


# --- Карточка: только заполненные поля ---


@pytest.mark.parametrize(
    ("headers", "values", "expected", "absent"),
    [
        pytest.param(
            NOTES_HEADERS,
            ["id1", "Blog", "Post", "Desc", "", "", "", "Nice"],
            ["SOURCE:", "TITLE:", "DESCRIPTION:", "COMMENT:"],
            ["URL", SCREEN_HEADER, "<b>ID:</b>", "STATUS"],
            id="only-filled-fields",
        ),
        pytest.param(
            NOTES_HEADERS,
            ["id1", "Blog", "Post", "-", "—", "", ""],
            ["TITLE:"],
            ["DESCRIPTION", "URL"],
            id="skips-placeholders",
        ),
        pytest.param(
            NOTES_HEADERS,
            ["id1", "Blog", "<script>", "", "", "", ""],
            ["&lt;script&gt;"],
            ["<script>"],
            id="escapes-html",
        ),
        pytest.param(
            [*NOTES_HEADERS[:-1], "PRICE", COMMENT_HEADER],
            ["id1", "Shop", "Item", "", "", "", "", "10$", ""],
            ["PRICE:"],
            [COMMENT_HEADER, "STATUS"],
            id="custom-columns",
        ),
    ],
)
def test_card_lines_formatting(
    headers: list[str],
    values: list[str],
    expected: list[str],
    absent: list[str],
) -> None:
    """Карточка: только заполненные поля, без прочерков, с экранированием HTML."""
    text = "\n".join(note_card_lines(headers, values))

    assert all(chunk in text for chunk in expected)
    assert all(chunk not in text for chunk in absent)


def test_card_fields_separated_by_blank_line() -> None:
    """Финальный текст карточки разделяет поля пустой строкой."""
    ctx = _make_context(
        ID="id1",
        SOURCE="Blog",
        TITLE="Post",
        DESCRIPTION="Desc",
        COMMENT="Nice",
    )

    blocks = ctx.card_text().split("\n\n")

    assert len(blocks) == 5
    assert blocks[0].startswith("<b>SOURCE:</b>")
    assert "\n" not in ctx.card_text().replace("\n\n", "")


def test_note_context_editable_columns_exclude_id_and_screen() -> None:
    """Править текстом можно всё, кроме ID и SCREEN."""
    ctx = _make_context(ID="id1", SOURCE="Blog", TITLE="Post")
    editable = [name for _, name in ctx.editable_columns()]

    assert "ID" not in editable and SCREEN_HEADER not in editable
    assert TITLE_HEADER in editable and COMMENT_HEADER in editable


def test_note_context_reads_screen_file_id() -> None:
    """file_id скриншота читается из колонки SCREEN."""
    ctx = _make_context(SOURCE="Blog", TITLE="Post", SCREEN="FILE_ID")

    assert ctx.screen == "FILE_ID"


def test_note_card_buttons() -> None:
    """Карточка: правка, удаление, скриншот, статусы и навигация."""
    markup = keyboards.note_card("id1", "Blog")
    keyboard = flat(markup)
    texts = [button.text for button in keyboard]
    datas = [button.callback_data for button in keyboard]

    # Статус пустой: ни ряда статусов, ни «Clear status» в карточке нет.
    assert texts == [
        buttons.EDIT_FIELD,
        buttons.PHOTO,
        buttons.DELETE_NOTE,
        buttons.BACK,
        buttons.TO_MAIN,
    ]
    assert buttons.CLEAR_STATUS not in texts
    assert not [data for data in datas if data.startswith(f"{Cb.NOTE_STATUS}:")]
    assert Cb.note_status_clear("id1") not in datas
    assert not any(
        label in texts
        for label in (
            f"✏️ {SOURCE_HEADER}",
            f"✏️ {TITLE_HEADER}",
            "✏️ DESCRIPTION",
            "✏️ URL",
            f"✏️ {COMMENT_HEADER}",
        )
    )
    assert Cb.note_edit_menu("id1") in datas
    assert Cb.note_del_ask("id1") in datas
    assert Cb.note_edit_cell("id1", 2) not in datas
    # «⬅️ Back» ведёт к источнику по note_id, а не по сырому имени.
    assert Cb.note_back("id1") in datas
    no_source_markup = keyboards.note_card("id1", "")
    assert flat(no_source_markup)[-2].callback_data == Cb.CANCEL_INPUT


def test_note_card_neighbor_buttons_only_show_available_directions() -> None:
    """Показываются только доступные переходы; крайние кнопки не зациклены."""
    first = flat(keyboards.note_card("id1", "Blog", None, "id2"))
    middle = flat(keyboards.note_card("id2", "Blog", "id1", "id3"))
    last = flat(keyboards.note_card("id3", "Blog", "id2", None))
    single = flat(keyboards.note_card("id1", "Blog"))
    no_source = flat(keyboards.note_card("id1", ""))

    first_nav = [
        button.callback_data
        for button in first
        if button.callback_data.startswith((f"{Cb.NOTE_PREV}:", f"{Cb.NOTE_NEXT}:"))
    ]
    assert first_nav == [Cb.note_next("id1")]
    first_nav_buttons = [
        button for button in first if button.callback_data in first_nav
    ]
    assert [button.text for button in first_nav_buttons] == [buttons.NEXT_NOTE]
    assert Cb.note_prev("id1") not in [button.callback_data for button in first]
    assert Cb.note_prev("id2") in [button.callback_data for button in middle]
    assert Cb.note_next("id2") in [button.callback_data for button in middle]
    assert Cb.note_prev("id3") in [button.callback_data for button in last]
    next_ref = Cb.parse_note(Cb.note_next("n1"), Cb.NOTE_NEXT)
    assert next_ref is not None and next_ref.note_id == "n1" and not next_ref.source
    assert not any(
        button.callback_data.startswith((f"{Cb.NOTE_PREV}:", f"{Cb.NOTE_NEXT}:"))
        for button in single + no_source
    )


def test_note_neighbor_navigation_uses_sorted_source_with_colon(
    use_repo: UseRepo,
) -> None:
    """Предыдущая/следующая открываются по TITLE внутри источника с двоеточием."""
    repo, _ = repo_for(
        [
            note_row("n2", "Recipes: Breakfast", "Banana"),
            note_row("n1", "Recipes: Breakfast", "Apple"),
            note_row("n3", "Recipes: Breakfast", "Carrot"),
            note_row("other", "Other", "Aardvark"),
        ]
    )
    use_repo(repo)

    next_callback = callback(Cb.note_next("n1"))
    asyncio.run(notes_handler.cb_note_neighbor(next_callback, FakeState()))
    next_card = next_callback.message.sent[-1]
    assert "Banana" in next_card["text"]
    assert Cb.note_prev("n2") in [
        button.callback_data for button in flat(next_card["reply_markup"])
    ]
    prev_callback = callback(Cb.note_prev("n3"))
    asyncio.run(notes_handler.cb_note_neighbor(prev_callback, FakeState()))
    assert "Banana" in prev_callback.message.sent[-1]["text"]
    assert next_callback.answers and prev_callback.answers


@pytest.mark.parametrize(
    ("rows", "note_id"),
    [
        pytest.param([note_row("only", "One", "Alone")], "only", id="single-note"),
        pytest.param([note_row("empty", "", "Unsorted")], "empty", id="no-source"),
    ],
)
def test_note_card_has_no_neighbor_navigation_without_siblings(
    use_repo: UseRepo, rows: list[list[str]], note_id: str
) -> None:
    """Единственная заметка и заметка без SOURCE не получают кнопки перехода."""
    repo, _ = repo_for(rows)
    use_repo(repo)
    note_message = message()

    asyncio.run(notes_handler.show_note(note_message, note_id))

    datas = [
        button.callback_data for button in flat(note_message.sent[-1]["reply_markup"])
    ]
    assert not any(
        data.startswith((f"{Cb.NOTE_PREV}:", f"{Cb.NOTE_NEXT}:")) for data in datas
    )


# --- Статус заметки ---


@pytest.mark.parametrize(
    ("raw", "status", "icon"),
    [
        pytest.param(
            buttons.STATUS_PLAN,
            buttons.STATUS_PLAN,
            buttons.STATUS_PLAN_ICON,
            id="plan",
        ),
        pytest.param(
            " in progress ",
            buttons.STATUS_IN_PROGRESS,
            buttons.STATUS_IN_PROGRESS_ICON,
            id="legacy-in-progress-alias",
        ),
        pytest.param(
            buttons.STATUS_DONE.upper(),
            buttons.STATUS_DONE,
            buttons.STATUS_DONE_ICON,
            id="done-case",
        ),
        pytest.param(
            buttons.STATUS_FAIL.lower(),
            buttons.STATUS_FAIL,
            buttons.STATUS_FAIL_ICON,
            id="fail-lower",
        ),
        pytest.param("", "", "", id="empty"),
        pytest.param("-", "", "", id="dash"),
        pytest.param("—", "", "", id="emdash"),
        pytest.param(buttons.STATUS_EMPTY_BUTTON, "", "", id="empty-word"),
        pytest.param("Unknown", "", "", id="unknown"),
    ],
)
def test_note_status_normalization(raw: str, status: str, icon: str) -> None:
    """Статус без учёта регистра/пробелов; ``Empty`` и прочерки — не статус."""
    assert normalize_status(raw) == status
    assert status_icon(raw) == icon


@pytest.mark.parametrize(
    ("status", "label"),
    [
        pytest.param(
            buttons.STATUS_PLAN,
            f"{buttons.STATUS_PLAN_ICON} <b>{buttons.STATUS_PLAN}</b>",
            id="plan",
        ),
        pytest.param(
            buttons.STATUS_IN_PROGRESS,
            f"{buttons.STATUS_IN_PROGRESS_ICON} <b>{buttons.STATUS_IN_PROGRESS}</b>",
            id="in-progress",
        ),
        pytest.param(
            buttons.STATUS_DONE.lower(),
            f"{buttons.STATUS_DONE_ICON} <b>{buttons.STATUS_DONE}</b>",
            id="done-case",
        ),
        pytest.param(
            buttons.STATUS_FAIL,
            f"{buttons.STATUS_FAIL_ICON} <b>{buttons.STATUS_FAIL}</b>",
            id="fail",
        ),
    ],
)
def test_card_shows_filled_status_on_top(status: str, label: str) -> None:
    """Заполненный статус — первым блоком карточки, в самой карточке его нет."""
    ctx = _make_context(ID="id1", SOURCE="Blog", TITLE="Post", STATUS=status)
    lines = note_card_lines(NOTES_HEADERS, ctx.note.values, title="Post")

    assert lines[0] == label
    assert lines[1] == "<b>Post</b>"
    assert not any("STATUS:" in line for line in lines)


@pytest.mark.parametrize("empty", ["", "-", "—", buttons.STATUS_EMPTY_BUTTON, "  "])
def test_card_hides_empty_status(empty: str) -> None:
    """Пустой/сброшенный статус в карточке не выводится и не добавляет кнопок."""
    ctx = _make_context(ID="id1", SOURCE="Blog", TITLE="Post", STATUS=empty)
    text = "\n".join(note_card_lines(NOTES_HEADERS, ctx.note.values))

    assert ctx.status == ""
    assert not any(
        icon in text
        for icon in (
            buttons.STATUS_PLAN_ICON,
            buttons.STATUS_IN_PROGRESS_ICON,
            buttons.STATUS_DONE_ICON,
            buttons.STATUS_FAIL_ICON,
        )
    )
    assert "STATUS" not in text


def test_card_with_status_offers_clear_button() -> None:
    """Заполненный статус добавляет «Clear status» и подсвечивает текущий."""
    markup = keyboards.note_card("id1", "Blog", status=buttons.STATUS_IN_PROGRESS)
    texts = [button.text for button in flat(markup)]
    datas = [button.callback_data for button in flat(markup)]

    assert texts.count(buttons.CLEAR_STATUS) == 1
    assert Cb.note_status_clear("id1") in datas


@pytest.mark.parametrize(
    ("status", "checked_slug"),
    [
        pytest.param(buttons.STATUS_PLAN, "plan", id="plan"),
        pytest.param(buttons.STATUS_IN_PROGRESS, "in_progress", id="progress"),
        pytest.param(buttons.STATUS_DONE, "done", id="done"),
        pytest.param(buttons.STATUS_FAIL, "fail", id="fail"),
        pytest.param(" in progress ", "in_progress", id="spaces"),
    ],
)
def test_card_status_row_single_row_with_heart(status: str, checked_slug: str) -> None:
    """Ряд статусов в один ряд; выбранный статус отмечен 💚."""
    assert buttons.STATUS_SELECTED_ICON == "💚"
    markup = keyboards.note_card("id1", "Blog", status=status)
    label_buttons = [
        button
        for button in flat(markup)
        if button.callback_data.startswith(f"{Cb.NOTE_STATUS}:")
    ]

    assert len(label_buttons) == 4
    # Ровно один ряд с четырьмя статусами.
    rows = [
        row
        for row in markup.inline_keyboard
        if any(b.callback_data.startswith(f"{Cb.NOTE_STATUS}:") for b in row)
    ]
    assert len(rows) == 1 and len(rows[0]) == 4
    texts = [button.text for button in label_buttons]
    checked_buttons = [
        button
        for button in label_buttons
        if button.callback_data.endswith(f":{checked_slug}")
    ]
    assert len(checked_buttons) == 1
    assert checked_buttons[0].text.endswith(buttons.STATUS_SELECTED_ICON)
    assert sum(text.endswith(buttons.STATUS_SELECTED_ICON) for text in texts) == 1


@pytest.mark.parametrize(
    ("raw", "status"),
    [
        pytest.param("plan", buttons.STATUS_PLAN, id="plan"),
        pytest.param("in_progress", buttons.STATUS_IN_PROGRESS, id="in-progress"),
        pytest.param("done", buttons.STATUS_DONE, id="done"),
        pytest.param("fail", buttons.STATUS_FAIL, id="fail"),
    ],
)
def test_card_status_button_writes_status(
    use_repo: UseRepo, raw: str, status: str
) -> None:
    """Кнопка статуса пишет STATUS и перерисовывает карточку на месте (edit_text)."""
    repo, sheet = repo_for([note_row("1", "Blog", "Post")])
    use_repo(repo)

    status_callback = callback(Cb.note_status("1", raw))
    asyncio.run(notes_handler.cb_note_status(status_callback))

    assert rows_by_header(sheet)[0][STATUS_HEADER] == status
    msg = status_callback.message
    # Новое сообщение в чат не уходит — правится существующее.
    assert msg.sent == []
    edited = msg.edited[-1]
    assert edited["kind"] == "edit"
    assert status in edited["text"]
    texts = [button.text for button in flat(edited["reply_markup"])]
    assert buttons.CLEAR_STATUS in texts


def test_clear_status_empties_cell(use_repo: UseRepo) -> None:
    """«Clear status» очищает STATUS на месте: статус и кнопка сброса исчезают."""
    repo, sheet = repo_for([note_row("1", "Blog", "Post", status=buttons.STATUS_DONE)])
    use_repo(repo)

    clear_callback = callback(Cb.note_status_clear("1"))
    asyncio.run(notes_handler.cb_note_status_clear(clear_callback))

    assert rows_by_header(sheet)[0][STATUS_HEADER] == ""
    msg = clear_callback.message
    assert msg.sent == []
    edited = msg.edited[-1]
    assert edited["kind"] == "edit"
    assert buttons.STATUS_DONE not in edited["text"]
    texts = [button.text for button in flat(edited["reply_markup"])]
    assert buttons.CLEAR_STATUS not in texts


def test_status_button_edits_caption_of_photo_card(use_repo: UseRepo) -> None:
    """Карточка с фото меняет статус подписью (edit_caption) без answer_photo."""
    repo, sheet = repo_for([note_row("1", "Blog", "Post", screen="file-id")])
    use_repo(repo)

    msg = FakeMessage(photo=[object()])
    status_callback = callback(Cb.note_status("1", "done"), msg=msg)
    asyncio.run(notes_handler.cb_note_status(status_callback))

    assert rows_by_header(sheet)[0][STATUS_HEADER] == buttons.STATUS_DONE
    assert msg.sent == []
    edited = msg.edited[-1]
    assert edited["kind"] == "caption"
    assert buttons.STATUS_DONE in edited["caption"]
    assert msg.caption == edited["caption"]
    texts = [button.text for button in flat(edited["reply_markup"])]
    assert buttons.CLEAR_STATUS in texts


def test_edit_field_accepts_any_column_except_id_and_screen() -> None:
    """Полевая правка доступна для любой колонки, кроме ID и SCREEN."""
    headers = [*NOTES_HEADERS[:-1], "RATING", COMMENT_HEADER]
    ctx = _make_context(headers=headers, SOURCE="Shop", TITLE="Item")
    markup = keyboards.edit_fields_only(ctx.editable_columns(), "id1")
    datas = [button.callback_data for button in flat(markup)]

    rating_col = headers.index("RATING") + 1
    screen_col = headers.index(SCREEN_HEADER) + 1
    assert Cb.note_edit_cell("id1", rating_col) in datas
    # ID и SCREEN не редактируются текстом.
    assert Cb.note_edit_cell("id1", 1) not in datas
    assert Cb.note_edit_cell("id1", screen_col) not in datas


@pytest.mark.parametrize(
    ("field", "expected", "absent"),
    [
        pytest.param(
            SOURCE_HEADER,
            [
                "<code>YouTube</code>",
                "<code>&lt;script&gt;</code>",
                "Current: <code>Blog</code>\n\nSend the new source name",
            ],
            ["or <code>-</code>", "<script>"],
            id="source-lists-sources",
        ),
        pytest.param(
            "URL",
            ["or <code>-</code> to clear it"],
            ["<code>YouTube</code>", "<code>&lt;script&gt;</code>"],
            id="url-hides-sources",
        ),
    ],
)
def test_edit_prompt_for_source_lists_existing_sources(
    use_repo: UseRepo, field: str, expected: list[str], absent: list[str]
) -> None:
    """Правка SOURCE показывает источники в <code>...</code>, обычная — нет."""
    repo, _ = repo_for(
        [
            note_row("a1", "Blog", "Post"),
            note_row("b2", "YouTube", "Video"),
            note_row("c3", "<script>", "Other"),
        ]
    )
    use_repo(repo)
    state = FakeState()
    col_index = NOTES_HEADERS.index(field) + 1
    edit_callback = callback(Cb.note_edit_cell("a1", col_index))

    asyncio.run(notes_handler.cb_edit_cell(edit_callback, state))

    text = edit_callback.message.sent[-1]["text"]
    assert all(part in text for part in expected)
    assert all(part not in text for part in absent)
    assert state.state == notes_handler.NoteStates.wait_value


@pytest.mark.parametrize(
    ("field", "value", "expected", "absent"),
    [
        pytest.param(
            "URL",
            "https://x.test/a?b=1",
            [
                "Column: <b>URL</b>\n\n"
                "Current: <code>https://x.test/a?b=1</code>\n\n"
                "Send the new value"
            ],
            [],
            id="filled-value",
        ),
        pytest.param(
            "URL",
            "<b>raw</b>",
            [
                "Column: <b>URL</b>\n\n"
                "Current: <code>&lt;b&gt;raw&lt;/b&gt;</code>\n\n"
                "Send the new value"
            ],
            ["<code><b>raw</b></code>"],
            id="escaped-value",
        ),
        pytest.param(
            "URL",
            "",
            ["Column: <b>URL</b>\n\nSend the new value"],
            ["Current:"],
            id="empty",
        ),
        pytest.param("URL", "-", ["Send the new value"], ["Current:"], id="dash"),
    ],
)
def test_edit_prompt_shows_current_value(
    use_repo: UseRepo, field: str, value: str, expected: list[str], absent: list[str]
) -> None:
    """Текущее значение ячейки показывается в <code>, пустая/«-» — не показывается.

    Строки «Column:», «Current:» и «Send the new value» разделены пустой строкой
    во всех вариантах подсказки, включая пустую ячейку и правку SOURCE.
    """
    row = note_row("a1", "Blog", "Post")
    row[NOTES_HEADERS.index(field)] = value
    repo, _ = repo_for([row])
    use_repo(repo)
    state = FakeState()
    col_index = NOTES_HEADERS.index(field) + 1
    edit_callback = callback(Cb.note_edit_cell("a1", col_index))

    asyncio.run(notes_handler.cb_edit_cell(edit_callback, state))

    text = edit_callback.message.sent[-1]["text"]
    assert all(part in text for part in expected)
    assert all(part not in text for part in absent)
    assert state.state == notes_handler.NoteStates.wait_value


@pytest.mark.parametrize(
    ("field", "attempt", "expected", "stored"),
    [
        pytest.param(
            SOURCE_HEADER,
            "-",
            buttons.EDIT_SOURCE_EMPTY,
            "Blog",
            id="source-kept",
        ),
        pytest.param(
            SOURCE_HEADER,
            "Resepies: Breakfast",
            buttons.NOTE_SAVED,
            "Resepies: Breakfast",
            id="source-changed",
        ),
        pytest.param(
            COMMENT_HEADER,
            "-",
            buttons.NOTE_SAVED,
            "",
            id="comment-cleared",
        ),
    ],
)
def test_edit_cell_saves_or_rejects_value(
    use_repo: UseRepo, field: str, attempt: str, expected: str, stored: str
) -> None:
    """Ввод текста: SOURCE «-» не чистит, остальное пишется как есть."""
    repo, sheet = repo_for([note_row("a1", "Blog", "Post", comment="Old")])
    use_repo(repo)
    state = FakeState()
    col_index = NOTES_HEADERS.index(field) + 1
    asyncio.run(state.update_data(note_id="a1", col_index=col_index))
    value_message = message(attempt, user_id=1)

    asyncio.run(notes_handler.got_field_value(value_message, state))

    texts = [sent["text"] for sent in value_message.sent]
    assert expected in texts
    assert rows_by_header(sheet)[0][field] == stored
    waiting = notes_handler.NoteStates.wait_value
    assert state.state == (waiting if expected == buttons.EDIT_SOURCE_EMPTY else None)


# --- Скриншот ---


class _Photo:
    """Один размер фото: Telegram отдаёт список, бот берёт последний."""

    def __init__(self, file_id: str) -> None:
        self.file_id = file_id


def test_screenshot_saves_file_id_into_screen(
    use_repo: UseRepo,
) -> None:
    """Фото приходит сценарием: ``message.photo[-1].file_id`` пишется в SCREEN."""
    repo, sheet = repo_for([note_row("1", "Blog", "Post")])
    use_repo(repo)
    state = FakeState()
    asyncio.run(state.update_data(note_id="1"))
    photo_message = message("", user_id=7)
    photo_message.photo = [_Photo("small"), _Photo("big_file_id")]

    asyncio.run(notes_handler.got_photo(photo_message, state))

    data = rows_by_header(sheet)
    assert data[0][SCREEN_HEADER] == "big_file_id"
    assert state.state is None


def test_screenshot_uses_screen_column_not_comment(
    use_repo: UseRepo,
) -> None:
    """SCREEN берётся по имени колонки, даже если пользовательские вклинились."""
    headers = [*NOTES_HEADERS[:-1], "RATING", COMMENT_HEADER]
    repo, sheet = repo_for(
        [["1", "Blog", "Post", "", "", "", "", ""]],
        headers=headers,
    )
    use_repo(repo)
    state = FakeState()
    asyncio.run(state.update_data(note_id="1"))
    rating_message = message("", user_id=7)
    rating_message.photo = [_Photo("rating_safe_id")]

    asyncio.run(notes_handler.got_photo(rating_message, state))

    data = rows_by_header(sheet)
    assert data[0][SCREEN_HEADER] == "rating_safe_id"
    assert not any(data[0][name] for name in ("RATING", COMMENT_HEADER))
    assert state.state is None


def test_screenshot_without_photo_sends_warning(
    use_repo: UseRepo,
) -> None:
    """Пустой список фото: предупреждение без записи в таблицу."""
    repo, sheet = repo_for([note_row("1", "Blog", "Post")])
    use_repo(repo)
    state = FakeState()
    asyncio.run(state.update_data(note_id="1"))
    empty_photo_message = message("", user_id=7)
    empty_photo_message.photo = []

    asyncio.run(notes_handler.got_photo(empty_photo_message, state))

    assert len(empty_photo_message.sent) == 1
    assert "Please send a photo" in empty_photo_message.sent[0]["text"]
    assert sheet.rows[1] == note_row("1", "Blog", "Post") and state.state is None


def test_screenshot_without_screen_column_reports_error(
    use_repo: UseRepo,
) -> None:
    """Нет колонки SCREEN: ValueError перехвачен, бот не падает."""
    headers = [header for header in NOTES_HEADERS if header != SCREEN_HEADER]
    repo, sheet = repo_for(
        [["1", "Blog", "Post", "", "", ""]],
        headers=headers,
    )
    use_repo(repo)
    state = FakeState()
    asyncio.run(state.update_data(note_id="1"))
    no_screen_message = message("", user_id=7)
    no_screen_message.photo = [_Photo("file_id")]

    asyncio.run(notes_handler.got_photo(no_screen_message, state))

    assert len(no_screen_message.sent) == 1
    assert "SCREEN" in no_screen_message.sent[0]["text"]
    assert sheet.rows[1] == ["1", "Blog", "Post", "", "", ""] and state.state is None


# --- Поиск по названию ---


def test_search_by_title_opens_single_card(
    use_repo: UseRepo,
) -> None:
    """Уникальное имя, отправленное текстом, сразу открывает карточку."""
    repo, _ = repo_for(
        [note_row("1", "Blog", "FlexiTech"), note_row("2", "Blog", "Yandex")]
    )
    use_repo(repo)
    search_message = message("flexitech", user_id=1)
    state = FakeState()

    asyncio.run(notes_handler.search_by_title(search_message, state))

    assert len(search_message.sent) == 1
    text = search_message.sent[-1]["text"].lower()
    assert "flexitech" in text and "yandex" not in text
    datas = [
        button.callback_data for button in flat(search_message.sent[-1]["reply_markup"])
    ]
    assert Cb.note_edit_menu("1") in datas


def test_search_by_contact_opens_matching_card(use_repo: UseRepo) -> None:
    """Если TITLE не совпал, телефон ищется в контактной колонке."""
    repo, _ = repo_for(
        [["1", "Blog", "Contact name", "+1 (555) 010-20", "", ""]],
        headers=["ID", "SOURCE", "TITLE", "CONTACT", "SCREEN", "COMMENT"],
    )
    use_repo(repo)
    search_message = message("55501020", user_id=1)

    asyncio.run(notes_handler.search_by_title(search_message, FakeState()))

    assert "Contact name" in search_message.sent[-1]["text"]
    assert Cb.note_edit_menu("1") in [
        button.callback_data for button in flat(search_message.sent[-1]["reply_markup"])
    ]


def test_search_by_title_lists_several_matches(
    use_repo: UseRepo,
) -> None:
    """Несколько совпадений — нумерованный список с кнопками-номерами."""
    repo, _ = repo_for(
        [
            note_row("1", "Blog", "Yandex Zen"),
            note_row("2", "News", "Yandex Music"),
        ]
    )
    use_repo(repo)
    multi_message = message("yandex", user_id=1)
    state = FakeState()

    asyncio.run(notes_handler.search_by_title(multi_message, state))

    sent = multi_message.sent[-1]
    assert all(
        part in sent["text"]
        for part in (
            "1. <code>Yandex Zen</code> (<i>Blog</i>)",
            "2. <code>Yandex Music</code> (<i>News</i>)",
        )
    )
    keyboard = flat(sent["reply_markup"])
    assert [button.text for button in keyboard][:2] == ["1", "2"]
    assert any(
        button.callback_data.startswith(f"{Cb.NOTE_VIEW}:") for button in keyboard
    )


def test_search_by_title_nothing_found(
    use_repo: UseRepo,
) -> None:
    """Ничего не нашлось — сообщение с экранированным запросом."""
    repo, _ = repo_for([note_row("1", "Blog", "FlexiTech")])
    use_repo(repo)
    nothing_message = message("<script>", user_id=1)
    state = FakeState()

    asyncio.run(notes_handler.search_by_title(nothing_message, state))

    sent = nothing_message.sent[-1]
    text = sent["text"]
    assert text.startswith(buttons.NOTHING_FOUND.split("{")[0])
    assert "&lt;script&gt;" in text and "<script>" not in text
    datas = [button.callback_data for button in flat(sent["reply_markup"])]
    assert Cb.NOTE_ADD in datas and Cb.TO_MAIN in datas


def test_search_ignores_commands(
    use_repo: UseRepo,
) -> None:
    """Слэш-команды не перехватываются поиском."""
    repo, _ = repo_for([note_row("1", "Blog", "FlexiTech")])
    use_repo(repo)
    command_message = message("/start", user_id=1)
    state = FakeState()

    asyncio.run(notes_handler.search_by_title(command_message, state))

    assert command_message.sent == []


def test_source_note_number_opens_from_full_list(use_repo: UseRepo) -> None:
    """Номер из чата использует полный список всех заметок источника."""
    repo, _ = repo_for(
        [note_row(f"n{index}", "Blog", f"Note {index:02d}") for index in range(1, 49)]
    )
    use_repo(repo)
    state = FakeState()
    asyncio.run(sources_handler.cb_manage_sources(callback(Cb.MENU_SOURCES), state))
    asyncio.run(sources_handler.cb_source_manage(callback(Cb.src_manage(0)), state))
    asyncio.run(
        sources_handler.cb_source_all_notes(callback(Cb.src_all_notes(0)), state)
    )

    selected = message("41", user_id=1)
    asyncio.run(notes_handler.search_by_title(selected, state))

    assert "Note 41" in selected.sent[-1]["text"]


@pytest.mark.parametrize("source_note_ids", [None, ["n1"]])
def test_source_note_number_falls_back_to_title_search(
    use_repo: UseRepo, source_note_ids: list[str] | None
) -> None:
    """Без списка или при номере за диапазоном остаётся поиск по TITLE."""
    repo, _ = repo_for([note_row("n1", "Blog", "First"), note_row("n2", "Blog", "99")])
    use_repo(repo)
    state = FakeState()
    if source_note_ids is not None:
        state.data["source_note_ids"] = source_note_ids
    selected = message("99", user_id=1)

    asyncio.run(notes_handler.search_by_title(selected, state))

    assert "99" in selected.sent[-1]["text"]
    assert Cb.note_edit_menu("n2") in [
        button.callback_data for button in flat(selected.sent[-1]["reply_markup"])
    ]


# --- Вспомогательные тесты текста ---


def test_source_navigation_buttons(
    use_repo: UseRepo,
) -> None:
    """Sources manage — без Cancel; ввод TITLE — с Cancel."""
    by_source = keyboards.sources_manage(2)
    datas = [button.callback_data for button in flat(by_source)]
    assert Cb.CANCEL_INPUT not in datas and Cb.TO_MAIN in datas

    repo, _ = repo_for([note_row("1", "Blog", "a")])
    use_repo(repo)
    title_message = message("", user_id=1)
    state = FakeState()

    asyncio.run(notes_handler.ask_note_title(title_message, state, "Blog"))

    prompt = title_message.sent[-1]
    title_datas = [button.callback_data for button in flat(prompt["reply_markup"])]
    assert Cb.CANCEL_INPUT in title_datas and Cb.TO_MAIN in title_datas


def test_split_messages_respects_limit() -> None:
    """Длинный текст режется на части не длиннее лимита без потерь."""
    text = "\n".join(f"line {index}" for index in range(200))
    parts = split_messages(text, limit=100)

    assert all(len(part) <= 100 for part in parts)
    assert "".join(parts) == text


def test_split_messages_short_text_single_part() -> None:
    """Короткий текст — одна часть, пустой — ни одной."""
    assert split_messages("hello") == ["hello"]
    assert split_messages("") == []


# --- Минимальная ширина пузыря с кнопками ---


def test_with_min_width() -> None:
    """Распорка нужна только короткому тексту и никогда не создаёт ``\n\n``."""
    short_targets = [
        "<b>" + "a" * 10 + "</b>",
        "Column: URL\n\n",
        "",
        "hi",
    ]
    for target in short_targets:
        padded = with_min_width(target)

        assert padded.endswith(WIDTH_SPACER)
        assert padded.count(WIDTH_SPACER) == 1 and "\n\n" not in padded
        assert with_min_width(padded) == padded
    # Текст с готовой распоркой — уже с одним переводом строки.
    assert with_min_width("Column: URL\n\n") == f"Column: URL\n{WIDTH_SPACER}"

    long_text = "Short line\n" + "x" * MIN_BUBBLE_WIDTH
    assert with_min_width(long_text) == long_text
    assert with_min_width(with_min_width(long_text)) == long_text
    assert WIDTH_SPACER not in with_min_width(long_text)


def test_note_delete_ask_shows_confirmation(use_repo: UseRepo) -> None:
    """Нажатие 'Delete' в карточке показывает подтверждение удаления."""
    repo, _ = repo_for([note_row("1", "Blog", "Note Title")])
    use_repo(repo)
    cb = callback(Cb.note_del_ask("1"))

    asyncio.run(notes_handler.cb_note_delete_ask(cb))

    assert len(cb.message.sent) == 1
    sent = cb.message.sent[-1]
    text = sent["text"]
    assert all(part in text for part in ("Delete note", "Note Title"))
    datas = [button.callback_data for button in flat(sent["reply_markup"])]
    assert Cb.note_del("1") in datas and Cb.note_view("1", "Blog") in datas


def test_note_delete_executes_under_user_lock(use_repo: UseRepo) -> None:
    """Подтверждение удаления удаляет строку и возвращает к списку заметок."""
    repo, sheet = repo_for([note_row("1", "Blog", "Note Title")])
    use_repo(repo)
    cb = callback(Cb.note_del("1"))
    state = FakeState()

    asyncio.run(notes_handler.cb_note_delete(cb, state))

    assert len(sheet.rows) == 1 and repo.get("1") is None  # Только шапка


def test_source_name_with_colon_accepted_in_handlers(use_repo: UseRepo) -> None:
    """Хендлеры принимают источник с ':' и при создании, и при переименовании."""
    repo, _ = repo_for([note_row("1", "Blog", "Title")])
    use_repo(repo)

    # Добавление
    msg_add = message("Resepies: Breakfast")
    state_add = FakeState()
    asyncio.run(sources_handler.got_new_source(msg_add, state_add))
    assert all("must not contain" not in sent["text"] for sent in msg_add.sent)
    assert "Resepies: Breakfast" in repo.list_sources()

    # Переименование
    msg_rename = message("Another: Source")
    state_rename = FakeState()
    asyncio.run(state_rename.update_data(source="Blog"))
    asyncio.run(sources_handler.got_renamed_source(msg_rename, state_rename))
    assert all("must not contain" not in sent["text"] for sent in msg_rename.sent)
    assert "Another: Source" in repo.list_sources()
    assert "Blog" not in repo.list_sources()


@pytest.mark.parametrize(
    "source",
    [
        pytest.param("Resepies: Breakfast", id="one-colon"),
        pytest.param("Blog: A: B", id="two-colons"),
        pytest.param("Time 12:30", id="time"),
    ],
)
def test_parse_note_keeps_colons_in_source(source: str) -> None:
    """``note_view:<id>:<source>`` не режет двоеточия внутри имени источника."""
    data = Cb.note_view("a1", source)

    ref = Cb.parse_note(data, Cb.NOTE_VIEW)

    assert ref is not None
    assert ref.note_id == "a1"
    assert ref.source == source


def test_plain_text_cleans_tags_and_unescapes_entities() -> None:
    """plain_text вырезает HTML-теги и декодирует HTML-сущности."""
    raw = "<b>Bold &amp; text</b> with <a href='http://x'>link</a>"
    assert plain_text(raw) == "Bold & text with link"


def test_is_quota_error_logic() -> None:
    """_is_quota_error проверяет 429 в APIError или слова quota/rate рядом с 429.

    Подходит и настоящий ``gspread.exceptions.APIError`` (класс ищется по имени
    в MRO), и его двойник в тестах — без импорта gspread в telegram_io.
    """
    import gspread.exceptions

    class DummyResponse:
        status_code = 429
        text = "Quota exceeded"

        def json(self) -> dict[str, object]:
            return {"error": {"code": 429, "message": "Quota exceeded"}}

    class FakeAPIError(Exception):
        """Двойник ``gspread.exceptions.APIError``: тот же класс по имени."""

        def __init__(self, response: object) -> None:
            super().__init__("APIError 429")
            self.response = response

    FakeAPIError.__name__ = "APIError"

    api_err = gspread.exceptions.APIError(DummyResponse())
    assert _is_quota_error(api_err) is True
    assert _is_quota_error(FakeAPIError(DummyResponse())) is True

    class Other(DummyResponse):
        status_code = 500

    assert _is_quota_error(FakeAPIError(Other())) is False
    assert _is_quota_error(Exception("429: rate limit exceeded")) is True
    assert _is_quota_error(Exception("Quota exceeded (code 429)")) is True
    assert _is_quota_error(Exception("Random 429 happened")) is False
    assert _is_quota_error(Exception("Other error")) is False
