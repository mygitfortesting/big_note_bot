"""Источники: нумерованный список, заметки источника, переименование, удаление."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any

import pytest

from handlers import sources_handler, wizard_handler
from handlers.notes_common import NoteStates
from services import buttons, keyboards
from services.callback import Cb
from services.sheets import (
    SCREEN_HEADER,
    SOURCE_HEADER,
    TITLE_HEADER,
    NoteRepository,
)
from tests.conftest import callback, flat, message
from tests.factories import note_row, repo_for, rows_by_header
from tests.fakes import FakeState

#: Фикстура ``use_repo`` из ``tests.conftest``.
UseRepo = Callable[[NoteRepository], NoteRepository]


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
    keyboard = flat(action["reply_markup"])
    texts = [button.text for button in keyboard]
    datas = [button.callback_data for button in keyboard]
    assert "1" in texts
    assert all(
        data in datas
        for data in (
            Cb.note_view("1", "Blog"),
            Cb.src_new_note(0),
            Cb.src_rename(0),
            Cb.src_del(0),
        )
    )
    assert Cb.src_show_notes(0) not in datas
    assert all(
        label in texts for label in (buttons.RENAME_SOURCE, buttons.DELETE_SOURCE)
    )
    assert "📂 Show notes" not in texts


def test_source_actions_legacy_show_notes(use_repo: UseRepo) -> None:
    """Старый callback «📂 Show notes» ведёт к единому экрану источника."""
    state = _open_sources(use_repo)
    show_callback = callback(Cb.src_show_notes(0))
    asyncio.run(sources_handler.cb_source_show_notes(show_callback, state))

    sent = show_callback.message.sent[-1]
    assert all(
        part in sent["text"]
        for part in (
            "<b>Blog</b>",
            "1. <code>a</code>",
            "2. <code>b</code>",
            "Choose an action:",
        )
    )
    texts = [button.text for button in flat(sent["reply_markup"])]
    assert texts[:2] == ["1", "2"]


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
    assert text.endswith("<b>COMMENT:</b> Note two") and "\n\n" not in text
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
    assert "1" in texts and "2" in texts
    assert all(
        data in datas
        for data in (
            Cb.note_view("1", "Blog"),
            Cb.note_view("2", "Blog"),
            Cb.src_manage(0),
            Cb.TO_MAIN,
        )
    )


def test_notes_list_is_numbered_with_code_names(use_repo: UseRepo) -> None:
    """Legacy «src_notes» открывает тот же единый экран источника."""
    repo, _ = repo_for(
        [note_row("a1", "Blog", "FlexiTech"), note_row("b2", "Blog", "Yandex")]
    )
    use_repo(repo)
    notes_callback = callback(Cb.src_notes("Blog"))

    asyncio.run(sources_handler.cb_source_notes(notes_callback, FakeState()))

    sent = notes_callback.message.sent[-1]
    assert "<b>Blog</b>" in sent["text"]
    keyboard = flat(sent["reply_markup"])
    texts = [button.text for button in keyboard]
    datas = [button.callback_data for button in keyboard]
    assert texts[:2] == ["1", "2"]
    assert all(
        data in datas
        for data in (Cb.note_view("a1", "Blog"), Cb.note_view("b2", "Blog"))
    )
    assert all(
        label in texts
        for label in (buttons.ADD_NOTE, buttons.RENAME_SOURCE, buttons.DELETE_SOURCE)
    )


def test_source_with_colon_opens_notes_from_buttons(use_repo: UseRepo) -> None:
    """Источник с ':' открывается из списка, а карточка возвращает в него.

    Сценарий собирает всё, что зависит от двоеточия в имени: номер в
    «🗂 Sources», кнопки-номера заметок с именем источника в callback_data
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
    assert Cb.note_view("b2", source) in datas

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
        "1",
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
                Cb.note_view("2", "YouTube"),
                Cb.src_all_notes(1),
                Cb.src_new_note(1),
                Cb.src_rename(1),
                Cb.src_del(1),
            )
        )
        assert state.data["source_list"] == ["Blog", "YouTube"]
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


# --- Постраничный список заметок источника (PAGE_SIZE = 40) ---


def _many_notes(count: int, source: str = "Blog") -> list[list[str]]:
    """``count`` заметок источника с ID ``n1..nN`` и заголовками по алфавиту."""
    return [
        note_row(f"n{index}", source, f"Note {index:02d}")
        for index in range(1, count + 1)
    ]


def _open_notes_page(use_repo: UseRepo, count: int) -> tuple[FakeState, dict[str, Any]]:
    """Источник с ``count`` заметками, открытый из «🗂 Sources» (первая страница)."""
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


def test_source_screen_pages_48_notes(use_repo: UseRepo) -> None:
    """48 заметок: первая страница 1..40, вторая — 41..48 с переходом и назад."""
    state, first = _open_notes_page(use_repo, 48)

    text = first["text"]
    assert "1. <code>Note 01</code>" in text
    assert "40. <code>Note 40</code>" in text
    assert "41. " not in text
    texts, datas = _text_buttons(first["reply_markup"])
    numbers = [str(number) for number in range(1, 41)]
    assert texts[:40] == numbers
    assert "41" not in texts
    assert texts[40] == "41–48 ▶️"
    assert datas[40] == Cb.src_page(0, 1, "m")
    assert "◀️" not in "".join(texts)

    # Страницы сохраняются в FSM: переход по кнопке ведёт на реальные заметки.
    assert state.data["source_list"] == ["Blog"]
    next_callback = callback(datas[40])
    asyncio.run(sources_handler.cb_source_page(next_callback, state))

    # Переход перерисовывает сообщение, а не шлёт новое.
    assert next_callback.message.sent == []  # type: ignore[attr-defined]
    second = next_callback.message.edited[-1]  # type: ignore[attr-defined]
    assert "41. <code>Note 41</code>" in second["text"]
    assert "48. <code>Note 48</code>" in second["text"]
    assert "40. " not in second["text"]
    texts, datas = _text_buttons(second["reply_markup"])
    assert texts[:8] == [str(number) for number in range(41, 49)]
    assert texts[8] == "◀️ 1–40"
    assert datas[8] == Cb.src_page(0, 0, "m")
    assert Cb.note_view("n41", "Blog") in datas
    assert Cb.note_view("n1", "Blog") not in datas

    back_callback = callback(datas[8])
    asyncio.run(sources_handler.cb_source_page(back_callback, state))

    back = back_callback.message.edited[-1]  # type: ignore[attr-defined]
    assert "1. <code>Note 01</code>" in back["text"]
    assert "41–48 ▶️" in _text_buttons(back["reply_markup"])[0]


def test_single_page_has_no_paging_row(use_repo: UseRepo) -> None:
    """Ровно 40 заметок — одна страница, ряд переключения не показывается."""
    _, first = _open_notes_page(use_repo, 40)

    texts, _ = _text_buttons(first["reply_markup"])
    assert texts[:40] == [str(number) for number in range(1, 41)]
    assert not [text for text in texts if "▶️" in text or "◀️" in text]


def test_show_all_notes_pages(use_repo: UseRepo) -> None:
    """«📖 Show all notes» тоже постранично: на второй странице 41..48."""
    state, _ = _open_notes_page(use_repo, 48)
    all_callback = callback(Cb.src_all_notes(0))
    asyncio.run(sources_handler.cb_source_all_notes(all_callback, state))

    last_part = all_callback.message.sent[-1]
    texts, datas = _text_buttons(last_part["reply_markup"])
    assert texts == [str(number) for number in range(1, 41)] + [
        "41–48 ▶️",
        buttons.BACK,
        buttons.TO_MAIN,
    ]

    next_callback = callback(datas[40])
    asyncio.run(sources_handler.cb_source_page(next_callback, state))

    second = next_callback.message.edited[-1]  # type: ignore[attr-defined]
    assert "48 note(s)" in second["text"]
    assert "<b>41.</b>" in second["text"] and "<b>48.</b>" in second["text"]
    assert "<b>40.</b>" not in second["text"]
    texts, datas = _text_buttons(second["reply_markup"])
    assert texts[0] == "41" and texts[-3] == "◀️ 1–40"
    assert Cb.src_manage(0) in datas and Cb.TO_MAIN in datas


def test_source_screen_keeps_source_actions_with_pages(use_repo: UseRepo) -> None:
    """Ряд пагинации не ломает действия: Show all / Add / Edit / Delete / Back."""
    _, first = _open_notes_page(use_repo, 48)

    texts, datas = _text_buttons(first["reply_markup"])
    tail = texts[41:]
    assert tail == [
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
            Cb.MENU_SOURCES,
            Cb.TO_MAIN,
        )
    )


def test_page_bounds_and_count() -> None:
    """Границы страниц и их количество по PAGE_SIZE заметок."""
    assert keyboards.PAGE_SIZE == 40
    assert keyboards.page_count(0) == 1
    assert keyboards.page_count(40) == 1
    assert keyboards.page_count(41) == 2
    assert keyboards.page_count(85) == 3
    assert keyboards.page_bounds(0, 48) == (0, 1, 40)
    assert keyboards.page_bounds(1, 48) == (1, 41, 48)
    # Страница за пределами списка прижимается к последней.
    assert keyboards.page_bounds(5, 48) == (1, 41, 48)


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
