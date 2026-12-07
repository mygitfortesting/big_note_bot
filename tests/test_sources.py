"""Источники: нумерованный список, заметки источника, переименование, удаление."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from handlers import notes_handler, sources_handler, wizard_handler
from handlers.notes_common import NoteStates
from services import buttons, keyboards
from services.callback import Cb
from services.sheets import (
    SCREEN_HEADER,
    SOURCE_HEADER,
    TITLE_HEADER,
)
from tests.conftest import UseRepo, callback, flat, message
from tests.factories import note_row, repo_for, rows_by_header
from tests.fakes import FakeState


def _open_sources(use_repo: UseRepo) -> FakeState:
    """Подменённый репозиторий и открытое меню «🗂 Sources» (0-based индексы)."""
    repo, _ = repo_for([note_row("1", "Blog", "a"), note_row("2", "Blog", "b")])
    use_repo(repo)
    state = FakeState()
    asyncio.run(sources_handler.cb_manage_sources(callback(Cb.MENU_SOURCES), state))
    return state


def test_new_source_is_added_as_blank_source(use_repo: UseRepo) -> None:
    """«🗂 Add source»: источник сохраняется сразу, без заметки и с 0."""
    repo, sheet = repo_for([])
    use_repo(repo)
    source_message = message("Instagram", user_id=1)
    state = FakeState()
    asyncio.run(state.set_state(NoteStates.wait_source))

    asyncio.run(sources_handler.got_new_source(source_message, state))

    assert state.state is None
    assert any("Source added" in item["text"] for item in source_message.sent)
    # Шапка + строка-болванка: только SOURCE, без ID и TITLE.
    assert len(sheet.rows) == 2
    assert sheet.rows[1][:3] == ["", "Instagram", ""]
    assert repo.list_sources_with_counts() == [("Instagram", 0)]
    assert repo.list_notes() == []


def test_sources_menu_numbers_and_opens_actions(use_repo: UseRepo) -> None:
    """«🗂 Sources» → список по номерам → выбор номера → действия."""
    repo, _ = repo_for([note_row("1", "Blog", "a"), note_row("2", "YouTube", "b")])
    use_repo(repo)
    state = FakeState()

    open_callback = callback(Cb.MENU_SOURCES)
    asyncio.run(sources_handler.cb_manage_sources(open_callback, state))

    sent = open_callback.message.sent[-1]
    assert "1. Blog -> 1" in sent["text"] and "2. YouTube -> 1" in sent["text"]
    numbers = [button.text for button in flat(sent["reply_markup"])]
    assert "1" in numbers and "2" in numbers
    assert state.data["source_list"] == ["Blog", "YouTube"]

    manage_callback = callback(Cb.src_manage(0))
    asyncio.run(sources_handler.cb_source_manage(manage_callback, state))

    action = manage_callback.message.sent[-1]
    text = action["text"]
    assert "Notes:" not in text
    assert all(
        part in text
        for part in ("<b>Blog</b>", "1. <code>a</code>", "Choose an action:")
    )
    # Номер заметки — в тексте, внизу — подсказка о вводе номера в чат.
    assert text.endswith(buttons.SOURCE_NOTES_NUMBER_HINT)
    keyboard = flat(action["reply_markup"])
    texts = [button.text for button in keyboard]
    datas = [button.callback_data for button in keyboard]
    assert texts == [
        buttons.SHOW_ALL_NOTES,
        buttons.ADD_NOTE,
        buttons.RENAME_SOURCE,
        buttons.DELETE_SOURCE,
        buttons.BACK,
        buttons.TO_MAIN,
    ]
    assert all(
        data in datas
        for data in (
            Cb.src_all_notes(0),
            Cb.src_new_note(0),
            Cb.src_rename(0),
            Cb.src_del(0),
        )
    )
    assert state.data["source_note_ids"] == ["1"]


@pytest.mark.parametrize(
    "route",
    [
        pytest.param("src_show_notes", id="show-notes"),
        pytest.param("src_notes", id="legacy-notes"),
    ],
)
def test_source_notes_routes_show_same_numbered_screen(
    use_repo: UseRepo, route: str
) -> None:
    """Оба legacy callback открывают единый нумерованный экран источника."""
    if route == "src_show_notes":
        state = _open_sources(use_repo)
        source_callback = callback(Cb.src_show_notes(0))
    else:
        repo, _ = repo_for([note_row("1", "Blog", "a"), note_row("2", "Blog", "b")])
        use_repo(repo)
        state = FakeState()
        source_callback = callback(Cb.src_notes("Blog"))

    asyncio.run(sources_handler.cb_source_notes(source_callback, state))

    sent = source_callback.message.sent[-1]
    assert all(
        part in sent["text"]
        for part in (
            "<b>Blog</b>",
            "1. <code>a</code>",
            "2. <code>b</code>",
            "Choose an action:",
        )
    )
    keyboard = flat(sent["reply_markup"])
    assert [button.text for button in keyboard] == [
        buttons.SHOW_ALL_NOTES,
        buttons.ADD_NOTE,
        buttons.RENAME_SOURCE,
        buttons.DELETE_SOURCE,
        buttons.BACK,
        buttons.TO_MAIN,
    ]
    assert not [
        button.callback_data
        for button in keyboard
        if button.callback_data.startswith(f"{Cb.NOTE_VIEW}:")
    ]


def test_empty_source_manage_screen(use_repo: UseRepo) -> None:
    """Экран источника без заметок: заголовок и действия с подписями."""
    repo, _ = repo_for([])
    repo.add_source("Podcast")
    use_repo(repo)
    state = FakeState()

    asyncio.run(sources_handler.cb_manage_sources(callback(Cb.MENU_SOURCES), state))
    manage_callback = callback(Cb.src_manage(0))
    asyncio.run(sources_handler.cb_source_manage(manage_callback, state))

    sent = manage_callback.message.sent[-1]
    assert "<b>Podcast</b>" in sent["text"]
    assert "Choose an action:" in sent["text"]
    texts = [button.text for button in flat(sent["reply_markup"])]
    assert texts == [
        buttons.SHOW_ALL_NOTES,
        buttons.ADD_NOTE,
        buttons.RENAME_SOURCE,
        buttons.DELETE_SOURCE,
        buttons.BACK,
        buttons.TO_MAIN,
    ]


def test_source_actions_show_all_notes(use_repo: UseRepo) -> None:
    """«📖 Show all notes»: полные поля всех заметок источника."""
    repo, _ = repo_for(
        [
            note_row("1", "Blog", "First", description="Desc one"),
            note_row("2", "Blog", "Second", comment="Note two"),
        ]
    )
    use_repo(repo)
    state = FakeState()

    asyncio.run(sources_handler.cb_manage_sources(callback(Cb.MENU_SOURCES), state))
    manage_callback = callback(Cb.src_manage(0))
    asyncio.run(sources_handler.cb_source_manage(manage_callback, state))

    manage = manage_callback.message.sent[-1]
    keyboard = flat(manage["reply_markup"])
    datas = [button.callback_data for button in keyboard]
    assert buttons.SHOW_ALL_NOTES in [button.text for button in keyboard]
    assert Cb.src_all_notes(0) in datas

    all_callback = callback(Cb.src_all_notes(0))
    asyncio.run(sources_handler.cb_source_all_notes(all_callback, state))

    sent = all_callback.message.sent[-1]
    text = sent["text"]
    # Компактная сводка: черта сразу под шапкой и без пустых строк.
    assert text.startswith("📂 <b>Blog</b> — 2 note(s):\n━━━━━━━━━━\n")
    digest, hint = text.rsplit("\n\n", maxsplit=1)
    assert digest.endswith("<b>COMMENT:</b> Note two") and "\n\n" not in digest
    assert hint == buttons.SOURCE_NOTES_NUMBER_HINT
    assert all(
        part in text
        for part in (
            "<b>TITLE:</b> First\n<b>DESCRIPTION:</b> Desc one",
            "<b>TITLE:</b> Second\n<b>COMMENT:</b> Note two",
            "<b>1.</b>\n",
            "<b>2.</b>\n",
        )
    )
    assert "ID" not in text and SCREEN_HEADER not in text
    keyboard = flat(sent["reply_markup"])
    texts = [button.text for button in keyboard]
    datas = [button.callback_data for button in keyboard]
    assert texts == [buttons.BACK, buttons.TO_MAIN]
    # Кнопок-номеров заметок нет: заметка открывается номером из чата.
    assert not [data for data in datas if data.startswith(f"{Cb.NOTE_VIEW}:")]
    assert all(
        data in datas
        for data in (
            Cb.src_manage(0),
            Cb.TO_MAIN,
        )
    )


def test_source_with_colon_opens_notes_from_buttons(use_repo: UseRepo) -> None:
    """Источник с ':' открывается из списка, а карточка возвращает в него.

    Сценарий собирает всё, что зависит от двоеточия в имени: номер в
    «🗂 Sources», номер заметки из чата (``source_note_ids`` в FSM)
    и «⬅️ Back» из карточки (там — только ``note_id``).
    """
    source = "Resepies: Breakfast"
    repo, _ = repo_for(
        [note_row("a1", "Blog", "Other"), note_row("b2", source, "Pancakes")]
    )
    use_repo(repo)
    state = FakeState()
    asyncio.run(sources_handler.show_sources_manage(message("/start"), state, repo))

    # Номер источника в списке -> заметки источника: имя идёт из FSM-списка.
    manage_callback = callback(Cb.src_manage(1))
    asyncio.run(sources_handler.cb_source_manage(manage_callback, state))

    sent = manage_callback.message.sent[-1]
    assert source in sent["text"] and "Pancakes" in sent["text"]
    datas = [button.callback_data for button in flat(sent["reply_markup"])]
    assert not [data for data in datas if data.startswith(f"{Cb.NOTE_VIEW}:")]
    assert state.data["source_note_ids"] == ["b2"]

    # «⬅️ Back» из карточки ведёт по note_id, а не по сырому имени.
    back_callback = callback(Cb.note_back("b2"))
    asyncio.run(sources_handler.cb_note_back(back_callback, state))

    assert back_callback.data == "note_back:b2"
    back_sent = back_callback.message.sent[-1]
    assert source in back_sent["text"] and "Pancakes" in back_sent["text"]
    assert "Other" not in back_sent["text"]


def test_source_screen_same_from_menu_and_note_back(use_repo: UseRepo) -> None:
    """«🗂 Sources» и «⬅️ Back» из карточки открывают один и тот же экран.

    FSM после карточки (рестарт/поиск) пуст — список источников и номер
    всё равно берутся из таблицы, а `source_list` заполняется заново.
    """
    repo, _ = repo_for([note_row("1", "Blog", "a"), note_row("2", "YouTube", "b")])
    use_repo(repo)
    expected_texts = [
        buttons.SHOW_ALL_NOTES,
        buttons.ADD_NOTE,
        buttons.RENAME_SOURCE,
        buttons.DELETE_SOURCE,
        buttons.BACK,
        buttons.TO_MAIN,
    ]

    from_menu = FakeState()
    asyncio.run(sources_handler.cb_manage_sources(callback(Cb.MENU_SOURCES), from_menu))
    manage_callback = callback(Cb.src_manage(1))
    asyncio.run(sources_handler.cb_source_manage(manage_callback, from_menu))
    from_menu_sent = manage_callback.message.sent[-1]

    # «⬅️ Back» из карточки заметки YouTube, FSM пуст (как после рестарта).
    empty_state = FakeState()
    back_callback = callback(Cb.note_back("2"))
    asyncio.run(sources_handler.cb_note_back(back_callback, empty_state))
    back_sent = back_callback.message.sent[-1]

    for sent, state in (
        (from_menu_sent, from_menu),
        (back_sent, empty_state),
    ):
        assert all(
            part in sent["text"]
            for part in ("<b>YouTube</b>", "1. <code>b</code>", "Choose an action:")
        )
        keyboard = flat(sent["reply_markup"])
        assert [button.text for button in keyboard] == expected_texts
        datas = [button.callback_data for button in keyboard]
        assert all(
            data in datas
            for data in (
                Cb.src_all_notes(1),
                Cb.src_new_note(1),
                Cb.src_rename(1),
                Cb.src_del(1),
            )
        )
        assert state.data["source_list"] == ["Blog", "YouTube"]
        assert state.data["source_note_ids"] == ["2"]
    assert from_menu_sent["text"] == back_sent["text"]


def test_notes_list_edit_source_button_starts_rename(use_repo: UseRepo) -> None:
    """«✏️ Edit source» из единого экрана запускает переименование."""
    repo, _ = repo_for([note_row("a1", "Blog", "FlexiTech")])
    use_repo(repo)
    state = FakeState()

    asyncio.run(sources_handler.cb_source_notes(callback(Cb.src_notes("Blog")), state))
    edit_callback = callback(Cb.src_rename(0))
    asyncio.run(sources_handler.cb_source_rename(edit_callback, state))

    assert state.state == NoteStates.wait_source_name
    assert state.data["source"] == "Blog"
    prompt = edit_callback.message.sent[-1]
    assert "Rename source" in prompt["text"]


def test_source_actions_add_note_skips_source_choice(use_repo: UseRepo) -> None:
    """«➕ Add note» сразу просит TITLE для этого источника."""
    repo, sheet = repo_for([note_row("1", "Blog", "a")])
    use_repo(repo)
    state = FakeState()

    asyncio.run(sources_handler.cb_manage_sources(callback(Cb.MENU_SOURCES), state))
    add_callback = callback(Cb.src_new_note(0))
    asyncio.run(sources_handler.cb_source_new_note(add_callback, state))

    assert state.state == NoteStates.wait_title
    assert state.data["source"] == "Blog"
    prompt = add_callback.message.sent[-1]
    assert "Source: <b>Blog</b>" in prompt["text"]

    title_message = message("Fresh", user_id=1)
    asyncio.run(wizard_handler.got_note_title(title_message, state))

    data = rows_by_header(sheet)
    assert [row[SOURCE_HEADER] for row in data] == ["Blog", "Blog"]
    assert "Fresh" in [row[TITLE_HEADER] for row in data]


@pytest.mark.parametrize(
    "saved",
    [
        pytest.param([], id="empty-fsm"),
        pytest.param(["Blog"], id="out-of-range"),
        pytest.param(["Blog", "News"], id="out-of-range-two"),
    ],
)
def test_saved_source_alerts_on_invalid_index(
    use_repo: UseRepo, saved: list[str]
) -> None:
    """Индекс вне сохранённого списка — alert SOURCE_LOST без падения."""
    repo, _ = repo_for([note_row("1", "Blog", "a")])
    use_repo(repo)
    state = FakeState()
    if saved:
        await_counts = [1] * len(saved)
        asyncio.run(state.update_data(source_list=saved, source_counts=await_counts))

    stale_callback = callback(Cb.src_manage(len(saved)))
    asyncio.run(sources_handler.cb_source_manage(stale_callback, state))

    assert stale_callback.answers, "Bot answered nothing"
    assert stale_callback.answers[-1] == {
        "text": buttons.SOURCE_LOST,
        "show_alert": True,
    }
    assert stale_callback.message.sent == []


def test_sources_menu_rename_flow(use_repo: UseRepo) -> None:
    """Переименование источника: Rename → новое имя → отчёт и возврат."""
    repo, sheet = repo_for([note_row("1", "Blog", "a"), note_row("2", "Blog", "b")])
    use_repo(repo)
    state = FakeState()

    asyncio.run(sources_handler.cb_manage_sources(callback(Cb.MENU_SOURCES), state))
    rename_callback = callback(Cb.src_rename(0))
    asyncio.run(sources_handler.cb_source_rename(rename_callback, state))

    assert state.state == NoteStates.wait_source_name
    assert state.data["source"] == "Blog"
    prompt = rename_callback.message.sent[-1]
    assert "Blog" in prompt["text"]
    prompt_datas = [button.callback_data for button in flat(prompt["reply_markup"])]
    assert Cb.CANCEL_INPUT in prompt_datas

    rename_message = message("Podcast", user_id=1)
    asyncio.run(sources_handler.got_renamed_source(rename_message, state))

    assert any(
        "Updated notes: <b>2</b>" in item["text"] for item in rename_message.sent
    )
    data = rows_by_header(sheet)
    assert {row[SOURCE_HEADER] for row in data} == {"Podcast"}
    # Отчёт и единый экран источника — всего 2 сообщения (без списка источников).
    assert len(rename_message.sent) == 2
    screen_text = rename_message.sent[-1]["text"]
    assert "1. Podcast (2)" not in screen_text
    assert "<b>Podcast</b>" in screen_text
    assert "Choose an action:" in screen_text
    assert state.data["source_list"] == ["Podcast"] and state.state is None


# --- Экран источника и «📖 Show all notes» — все заметки целиком ---


def _many_notes(count: int, source: str = "Blog") -> list[list[str]]:
    """``count`` заметок источника с ID ``n1..nN`` и заголовками по алфавиту."""
    return [
        note_row(f"n{index}", source, f"Note {index:02d}")
        for index in range(1, count + 1)
    ]


def _open_source_with_notes(
    use_repo: UseRepo, count: int
) -> tuple[FakeState, dict[str, Any]]:
    """Экран источника с ``count`` заметками, открытый из «🗂 Sources»."""
    repo, _ = repo_for(_many_notes(count))
    use_repo(repo)
    state = FakeState()
    asyncio.run(sources_handler.cb_manage_sources(callback(Cb.MENU_SOURCES), state))
    open_callback = callback(Cb.src_manage(0))
    asyncio.run(sources_handler.cb_source_manage(open_callback, state))
    return state, open_callback.message.sent[-1]


def _text_buttons(markup: Any) -> tuple[list[str], list[str]]:
    """Тексты и callback_data кнопок клавиатуры (в порядке показа)."""
    keyboard = flat(markup)
    return [str(b.text) for b in keyboard], [str(b.callback_data) for b in keyboard]


def _assert_no_note_number_buttons(markup: Any) -> None:
    """Номера заметок вводятся в чат, а не представлены кнопками."""
    texts, datas = _text_buttons(markup)
    assert not any(text.isdecimal() for text in texts)
    assert not any(data.startswith(f"{Cb.NOTE_VIEW}:") for data in datas)


def test_source_screen_shows_all_48_notes(use_repo: UseRepo) -> None:
    """48 заметок: экран источника показывает все, кнопок-номеров нет."""
    state, first = _open_source_with_notes(use_repo, 48)

    text = first["text"]
    assert "1. <code>Note 01</code>" in text
    assert "40. <code>Note 40</code>" in text
    assert "41. <code>Note 41</code>" in text
    assert "48. <code>Note 48</code>" in text
    assert text.endswith(buttons.SOURCE_NOTES_NUMBER_HINT)

    # Кнопок-номеров заметок и пагинации нет: только действия и навигация.
    texts, datas = _text_buttons(first["reply_markup"])
    assert texts == [
        buttons.SHOW_ALL_NOTES,
        buttons.ADD_NOTE,
        buttons.RENAME_SOURCE,
        buttons.DELETE_SOURCE,
        buttons.BACK,
        buttons.TO_MAIN,
    ]
    _assert_no_note_number_buttons(first["reply_markup"])
    assert not [data for data in datas if data.startswith(f"{Cb.SRC_PAGE}:")]

    # Полный список ID сохранён: номер в чате открывает нужную заметку.
    assert state.data["source_list"] == ["Blog"]
    assert state.data["source_note_ids"] == [f"n{number}" for number in range(1, 49)]
    selected = message("41", user_id=1)
    asyncio.run(notes_handler.search_by_title(selected, state))
    assert "Note 41" in selected.sent[-1]["text"]


@pytest.mark.parametrize("count", [1, 40, 41])
def test_source_screen_shows_all_note_counts(use_repo: UseRepo, count: int) -> None:
    """Граничные количества заметок отображаются без кнопок-номеров."""
    repo, _ = repo_for(_many_notes(count))
    use_repo(repo)
    state = FakeState()
    asyncio.run(sources_handler.cb_manage_sources(callback(Cb.MENU_SOURCES), state))
    open_callback = callback(Cb.src_manage(0))
    asyncio.run(sources_handler.cb_source_manage(open_callback, state))

    sent = open_callback.message.sent[-1]
    assert f"{count}. <code>Note {count:02d}</code>" in sent["text"]
    texts, _ = _text_buttons(sent["reply_markup"])
    assert not [text for text in texts if "▶️" in text or "◀️" in text]
    _assert_no_note_number_buttons(sent["reply_markup"])
    assert buttons.SOURCE_NOTES_NUMBER_HINT in sent["text"]


def test_show_all_notes_has_all_48_without_numbers(use_repo: UseRepo) -> None:
    """«📖 Show all notes»: все карточки сразу и подсказка."""
    state, _ = _open_source_with_notes(use_repo, 48)
    all_callback = callback(Cb.src_all_notes(0))
    asyncio.run(sources_handler.cb_source_all_notes(all_callback, state))

    sent = all_callback.message.sent[-1]
    text = sent["text"]
    assert "48 note(s)" in text
    assert "<b>1.</b>" in text and "<b>41.</b>" in text and "<b>48.</b>" in text
    texts, datas = _text_buttons(sent["reply_markup"])
    assert texts == [buttons.BACK, buttons.TO_MAIN]
    assert not [text for text in texts if "▶️" in text or "◀️" in text]
    _assert_no_note_number_buttons(sent["reply_markup"])
    assert Cb.src_manage(0) in datas and Cb.TO_MAIN in datas
    assert text.endswith(buttons.SOURCE_NOTES_NUMBER_HINT)
    assert state.data["source_note_ids"] == [f"n{number}" for number in range(1, 49)]

    # Номер из чата открывает заметку из полного списка.
    selected = message("48", user_id=1)
    asyncio.run(notes_handler.search_by_title(selected, state))
    assert "Note 48" in selected.sent[-1]["text"]


@pytest.mark.parametrize("mode", ["a", "m"])
def test_source_page_callback_redraws_whole_list(use_repo: UseRepo, mode: str) -> None:
    """Старые кнопки ``src_page`` перерисовывают экран всеми заметками."""
    state, _ = _open_source_with_notes(use_repo, 48)
    page_callback = callback(Cb.src_page(0, 1, mode))
    asyncio.run(sources_handler.cb_source_page(page_callback, state))

    redrawn = page_callback.message.edited[-1]  # type: ignore[attr-defined]
    assert "Note 48" in redrawn["text"]
    if mode == "a":
        assert "<b>48.</b>" in redrawn["text"]
        assert buttons.SOURCE_NOTES_NUMBER_HINT in redrawn["text"]
    texts, datas = _text_buttons(redrawn["reply_markup"])
    assert not [data for data in datas if data.startswith(f"{Cb.SRC_PAGE}:")]
    _assert_no_note_number_buttons(redrawn["reply_markup"])
    assert buttons.TO_MAIN in texts


def test_sources_menu_delete_flow(use_repo: UseRepo) -> None:
    """Удаление источника: Delete → подтверждение → Yes, delete."""
    repo, sheet = repo_for(
        [
            note_row("1", "Blog", "a"),
            note_row("2", "Blog", "b"),
            note_row("3", "X", "c"),
        ]
    )
    use_repo(repo)
    state = FakeState()

    asyncio.run(sources_handler.cb_manage_sources(callback(Cb.MENU_SOURCES), state))
    delete_callback = callback(Cb.src_del(0))
    asyncio.run(sources_handler.cb_source_delete(delete_callback, state))

    confirm = delete_callback.message.sent[-1]
    assert "Notes that will be deleted: <b>2</b>" in confirm["text"]
    confirm_datas = [button.callback_data for button in flat(confirm["reply_markup"])]
    assert Cb.src_del_confirm(0) in confirm_datas

    confirm_callback = callback(Cb.src_del_confirm(0))
    asyncio.run(sources_handler.cb_source_delete_confirm(confirm_callback, state))

    assert "Removed notes: <b>2</b>" in confirm_callback.message.sent[-2]["text"]
    data = rows_by_header(sheet)
    assert [row[SOURCE_HEADER] for row in data] == ["X"]
    assert state.data["source_list"] == ["X"]


def test_source_delete_count_is_fresh_after_opening_source_screen(
    use_repo: UseRepo,
) -> None:
    """Подтверждение удаления показывает число из актуального снимка."""
    repo, _ = repo_for([note_row("1", "Blog", "a"), note_row("2", "Blog", "b")])
    use_repo(repo)
    state = FakeState()

    asyncio.run(sources_handler.cb_source_notes(callback(Cb.src_notes("Blog")), state))
    assert state.data["source_counts"] == [2]
    repo.create("Blog", "Fresh")

    delete_callback = callback(Cb.src_del(0))
    asyncio.run(sources_handler.cb_source_delete(delete_callback, state))

    assert (
        "Notes that will be deleted: <b>3</b>"
        in (delete_callback.message.sent[-1]["text"])
    )
    confirm_callback = callback(Cb.src_del_confirm(0))
    asyncio.run(sources_handler.cb_source_delete_confirm(confirm_callback, state))
    assert "Removed notes: <b>3</b>" in confirm_callback.message.sent[-2]["text"]


# --- Статусы: значки в списках и фильтр на экране источника ---

_FILTER_LABELS = [
    buttons.STATUS_FILTER_ALL,
    buttons.STATUS_PLAN_BUTTON,
    buttons.STATUS_IN_PROGRESS_BUTTON,
    buttons.STATUS_DONE_BUTTON,
    buttons.STATUS_FAIL_BUTTON,
]


def _status_notes() -> list[list[str]]:
    """Источник: каждый поддерживаемый статус, без статуса и со сброшенным."""
    return [
        note_row("s1", "Blog", "alpha", status=buttons.STATUS_PLAN),
        note_row("s2", "Blog", "bravo", status=buttons.STATUS_IN_PROGRESS),
        note_row("s3", "Blog", "charlie", status=buttons.STATUS_DONE),
        note_row("s4", "Blog", "delta", status=buttons.STATUS_FAIL),
        note_row("s5", "Blog", "echo"),
        note_row("s6", "Blog", "foxtrot", status=buttons.STATUS_EMPTY_BUTTON),
    ]


def _open_status_source(use_repo: UseRepo) -> tuple[FakeState, dict[str, Any]]:
    """Экран источника со всеми статусами и пустой заметкой."""
    repo, _ = repo_for(_status_notes())
    use_repo(repo)
    state = FakeState()
    asyncio.run(sources_handler.cb_manage_sources(callback(Cb.MENU_SOURCES), state))
    open_callback = callback(Cb.src_manage(0))
    asyncio.run(sources_handler.cb_source_manage(open_callback, state))
    return state, open_callback.message.sent[-1]


def test_source_screen_shows_status_icons(use_repo: UseRepo) -> None:
    """Значок статуса — у заметок со статусом; у пустых и ``Empty`` — нет."""
    state, sent = _open_status_source(use_repo)
    text = sent["text"]

    assert f"{buttons.STATUS_PLAN_ICON} <code>alpha</code>" in text
    assert f"{buttons.STATUS_IN_PROGRESS_ICON} <code>bravo</code>" in text
    assert f"{buttons.STATUS_DONE_ICON} <code>charlie</code>" in text
    assert f"{buttons.STATUS_FAIL_ICON} <code>delta</code>" in text
    # Без статуса и со сброшенным ``Empty`` — только заголовок в <code>.
    for position, title in ((5, "echo"), (6, "foxtrot")):
        assert f"{position}. <code>{title}</code>" in text
        line = next(
            part
            for part in text.splitlines()
            if f"{position}. " in part and title in part
        )
        assert not any(
            icon in line
            for icon in (
                buttons.STATUS_PLAN_ICON,
                buttons.STATUS_IN_PROGRESS_ICON,
                buttons.STATUS_DONE_ICON,
                buttons.STATUS_FAIL_ICON,
            )
        )
    # Нумерация сквозная, полный список ID лежит в FSM.
    assert text.endswith(buttons.SOURCE_NOTES_NUMBER_HINT)
    assert state.data["source_note_ids"] == ["s1", "s2", "s3", "s4", "s5", "s6"]


def test_source_screen_status_filter_buttons(use_repo: UseRepo) -> None:
    """Фильтр статуса — у источника, где есть хотя бы одна заметка со статусом."""
    _, sent = _open_status_source(use_repo)
    texts, datas = _text_buttons(sent["reply_markup"])

    assert texts[:5] == _FILTER_LABELS
    assert datas[:5] == [
        Cb.src_status_filter(0, "all"),
        Cb.src_status_filter(0, "plan"),
        Cb.src_status_filter(0, "in_progress"),
        Cb.src_status_filter(0, "done"),
        Cb.src_status_filter(0, "fail"),
    ]
    # Ниже — обычные действия источника.
    assert texts[5:] == [
        buttons.SHOW_ALL_NOTES,
        buttons.ADD_NOTE,
        buttons.RENAME_SOURCE,
        buttons.DELETE_SOURCE,
        buttons.BACK,
        buttons.TO_MAIN,
    ]


def test_source_screen_without_statuses_has_no_filter(use_repo: UseRepo) -> None:
    """Источник без статусов: фильтр не показывается вовсе."""
    repo, _ = repo_for([note_row("1", "Blog", "a"), note_row("2", "Blog", "b")])
    use_repo(repo)
    state = FakeState()
    asyncio.run(sources_handler.cb_manage_sources(callback(Cb.MENU_SOURCES), state))
    open_callback = callback(Cb.src_manage(0))
    asyncio.run(sources_handler.cb_source_manage(open_callback, state))

    texts, datas = _text_buttons(open_callback.message.sent[-1]["reply_markup"])
    assert buttons.STATUS_FILTER_ALL not in texts
    assert not [data for data in datas if data.startswith(f"{Cb.SRC_STATUS_FILTER}:")]


@pytest.mark.parametrize(
    ("slug", "status", "icon", "title"),
    [
        pytest.param(
            "plan", buttons.STATUS_PLAN, buttons.STATUS_PLAN_ICON, "alpha", id="plan"
        ),
        pytest.param(
            "in_progress",
            buttons.STATUS_IN_PROGRESS,
            buttons.STATUS_IN_PROGRESS_ICON,
            "bravo",
            id="in-progress",
        ),
        pytest.param(
            "done", buttons.STATUS_DONE, buttons.STATUS_DONE_ICON, "charlie", id="done"
        ),
        pytest.param(
            "fail", buttons.STATUS_FAIL, buttons.STATUS_FAIL_ICON, "delta", id="fail"
        ),
    ],
)
def test_source_status_filter_redraws_screen(
    use_repo: UseRepo, slug: str, status: str, icon: str, title: str
) -> None:
    """Фильтр оставляет только заметки этого статуса; номер снова с 1."""
    state, _ = _open_status_source(use_repo)

    filter_callback = callback(Cb.src_status_filter(0, slug))
    asyncio.run(sources_handler.cb_source_status_filter(filter_callback, state))

    redrawn = filter_callback.message.edited[-1]  # type: ignore[attr-defined]
    text = redrawn["text"]
    assert "Status:</b>" in text and f"{icon} {status}" in text
    assert f"1. {icon} <code>{title}</code>" in text
    others = {"alpha", "bravo", "charlie", "delta"} - {title}
    assert not any(name in text for name in others)
    # «echo» и «foxtrot» без статуса в отфильтрованный список не попадают.
    assert "echo" not in text and "foxtrot" not in text
    note_ids = {"alpha": "s1", "bravo": "s2", "charlie": "s3", "delta": "s4"}
    assert state.data["source_note_ids"] == [note_ids[title]]
    # Подсказка и фильтр остаются на месте.
    assert text.endswith(buttons.SOURCE_NOTES_NUMBER_HINT)
    assert Cb.src_status_filter(0, "all") in [
        button.callback_data for button in flat(redrawn["reply_markup"])
    ]


def test_source_status_filter_all_restores_every_note(use_repo: UseRepo) -> None:
    """«All» сбрасывает фильтр: снова все заметки и полный ``source_note_ids``."""
    state, _ = _open_status_source(use_repo)
    asyncio.run(
        sources_handler.cb_source_status_filter(
            callback(Cb.src_status_filter(0, "done")), state
        )
    )

    all_callback = callback(Cb.src_status_filter(0, "all"))
    asyncio.run(sources_handler.cb_source_status_filter(all_callback, state))

    redrawn = all_callback.message.edited[-1]  # type: ignore[attr-defined]
    text = redrawn["text"]
    assert "Status:" not in text and "🔎" not in text
    assert all(
        title in text for title in ("alpha", "bravo", "charlie", "delta", "echo")
    )
    assert state.data["source_note_ids"] == ["s1", "s2", "s3", "s4", "s5", "s6"]


def test_show_all_notes_has_status_icons(use_repo: UseRepo) -> None:
    """«📖 Show all notes»: значки статуса после номеров, фильтр — на экране."""
    state, _ = _open_status_source(use_repo)

    all_callback = callback(Cb.src_all_notes(0))
    asyncio.run(sources_handler.cb_source_all_notes(all_callback, state))

    sent = all_callback.message.sent[-1]
    text = sent["text"]
    assert f"<b>1.</b> {buttons.STATUS_PLAN_ICON}" in text
    assert f"<b>2.</b> {buttons.STATUS_IN_PROGRESS_ICON}" in text
    assert f"<b>3.</b> {buttons.STATUS_DONE_ICON}" in text
    assert f"<b>4.</b> {buttons.STATUS_FAIL_ICON}" in text
    assert "<b>5.</b>\n" in text and "<b>6.</b>\n" in text
    assert text.endswith(buttons.SOURCE_NOTES_NUMBER_HINT)
    texts, datas = _text_buttons(sent["reply_markup"])
    assert texts == [buttons.BACK, buttons.TO_MAIN]
    assert Cb.src_manage(0) in datas and Cb.TO_MAIN in datas
    assert state.data["source_note_ids"] == [
        "s1",
        "s2",
        "s3",
        "s4",
        "s5",
        "s6",
    ]


def test_main_menu_button_is_primary_blue() -> None:
    """«🏠 Main menu» — синяя кнопка (``style="primary"``) во всех клавиатурах.

    Проверяются все 7 клавиатур из списка: главное меню, справка/предупреждения,
    карточка, компактный экран источника, «📖 Show all notes», «🗂 Sources»
    и «📋 Columns». В каждой — ровно одна кнопка ``Cb.TO_MAIN`` со стилем primary.
    """
    markups = {
        "back_to_main": keyboards.back_to_main(),
        "note_card": keyboards.note_card("id1", "Blog"),
        "source_actions": keyboards.source_actions(0),
        "source_notes_back": keyboards.source_notes_back(0),
        "sources_manage": keyboards.sources_manage(1),
        "columns_menu": keyboards.columns_menu(2),
    }
    for name, markup in markups.items():
        main_buttons = [
            button for button in flat(markup) if button.callback_data == Cb.TO_MAIN
        ]
        assert len(main_buttons) == 1, f"{name}: no Main menu button"
        button = main_buttons[0]
        assert button.text == buttons.TO_MAIN
        assert button.style == "primary", name
