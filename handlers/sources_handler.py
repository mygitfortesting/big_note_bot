"""
Хендлеры источников: добавление, нумерованный список, заметки источника,
переименование и удаление. Модуль сам собирает ``sources_router``.
Единый экран источника идёт через ``notes_common.render_or_send``; старые
callback-кнопки страниц перерисовывают полный список.
"""

from __future__ import annotations

import asyncio
import logging

from aiogram import F, Router, types
from aiogram.fsm.context import FSMContext

from handlers.notes_common import (
    NoteStates,
    has_any_status,
    note_title,
    render_or_send,
    repo_of,
    source_key,
    status_from_slug,
    write_user_id,
)
from handlers.wizard_handler import ask_note_title
from services import buttons, keyboards
from services.callback import Cb
from services.sheets import (
    SOURCE_HEADER,
    Note,
    NoteRepository,
    normalize_status,
    status_icon,
)
from services.telegram_io import (
    ack_callback,
    alert,
    send_error_message,
    send_parts,
    show_main_menu,
    status_message,
    user_lock,
)
from services.text_utils import (
    _numbered_lines,
    escape_html,
    matches_status,
    note_card_lines,
    note_status_icon,
    notes_digest_text,
    with_min_width,
)

logger = logging.getLogger(__name__)

sources_router = Router(name="sources")


async def show_sources_manage(
    event: types.Message | types.CallbackQuery,
    state: FSMContext | None = None,
    repo: NoteRepository | None = None,
) -> None:
    """
    «🗂 Sources»: пронумерованный список «1. Source (N)» и кнопки-номера.

    Список вместе с количеством заметок сохраняется в FSMContext: в
    callback_data уходит только номер, поэтому длина имён источников
    и их количество не упираются в лимит 64 байта.

    ``repo`` можно передать готовым: вызывающий код (переименование
    источника) уже его получил и не создаёт второй объект.
    """
    if repo is None:
        repo = repo_of(event)
    if repo is None:
        return
    try:
        counts = await asyncio.to_thread(repo.list_sources_with_counts)
    except Exception as e:
        logger.exception("Could not list sources for /sources")
        await send_error_message(event, e)
        return
    if state is not None:
        await state.clear()
        if counts:
            await _remember_source_list(state, counts)
    if not counts:
        await show_main_menu(event, buttons.NO_SOURCES, keyboards.back_to_main())
        return
    lines = [
        f"{index}. {escape_html(source)} -> {count}"
        for index, (source, count) in enumerate(counts, start=1)
    ]
    text = buttons.SOURCES_MANAGE_PROMPT + "\n\n" + "\n".join(lines)
    await send_parts(event, text, keyboards.sources_manage(len(counts)))


async def _remember_source_list(
    state: FSMContext,
    counts: list[tuple[str, int]],
) -> None:
    """Сохраняет упорядоченный список источников для кнопок-номеров."""
    await state.update_data(
        source_list=[source for source, _ in counts],
        source_counts=[count for _, count in counts],
    )


async def _saved_source(
    callback: types.CallbackQuery, state: FSMContext, index: int
) -> tuple[str, int] | None:
    """(источник, количество заметок) из сохранённого списка или None."""
    data = await state.get_data()
    sources = data.get("source_list") or []
    counts = data.get("source_counts") or []
    if not 0 <= index < len(sources):
        await alert(callback, buttons.SOURCE_LOST)
        return None
    count = int(counts[index]) if index < len(counts) else 0
    return str(sources[index]), count


async def _page_source(
    callback: types.CallbackQuery,
    state: FSMContext,
    repo: NoteRepository,
    index: int,
) -> str | None:
    """Источник для переключения страницы: из FSM, а при пустом FSM — из таблицы."""
    data = await state.get_data()
    sources = data.get("source_list") or []
    if 0 <= index < len(sources):
        return str(sources[index])
    try:
        fresh = list(await asyncio.to_thread(repo.list_sources))
    except Exception as e:
        await send_error_message(callback, e)
        return None
    if not 0 <= index < len(fresh):
        await alert(callback, buttons.SOURCE_LOST)
        return None
    await state.update_data(source_list=fresh)
    return fresh[index]


async def _resolve_saved_source(
    callback: types.CallbackQuery, state: FSMContext, prefix: str
) -> tuple[int, str, int] | None:
    """(номер в списке, источник, количество заметок) из callback_data + FSM."""
    index = Cb.parse_source_index(callback.data or "", prefix)
    if index is None:
        return None
    saved = await _saved_source(callback, state, index)
    if saved is None:
        return None
    source, count = saved
    return index, source, count


@sources_router.callback_query(F.data.startswith(f"{Cb.NOTE_BACK}:"))
async def cb_note_back(callback: types.CallbackQuery, state: FSMContext) -> None:
    """«⬅️ Back» из карточки: список заметок источника найденной заметки."""
    await ack_callback(callback)
    ref = Cb.parse_note(callback.data or "", Cb.NOTE_BACK)
    repo = repo_of(callback)
    if ref is None or repo is None:
        return
    try:
        note, headers = await asyncio.to_thread(repo.get_with_headers, ref.note_id)
    except Exception as e:
        await send_error_message(callback, e)
        return
    if note is None:
        await alert(callback, buttons.SOURCE_LOST)
        return
    source = note.field(headers, SOURCE_HEADER).strip()
    if not source:
        await show_main_menu(callback, buttons.SOURCE_LOST, keyboards.back_to_main())
        return
    await state.clear()
    try:
        await show_source_screen(callback, state, repo, source)
    except Exception as e:
        await send_error_message(callback, e)


@sources_router.callback_query(F.data.startswith(f"{Cb.SRC_SHOW_NOTES}:"))
@sources_router.callback_query(F.data.startswith(f"{Cb.SRC_NOTES}:"))
async def cb_source_notes(callback: types.CallbackQuery, state: FSMContext) -> None:
    """Все заметки источника по алфавиту (TITLE без учёта регистра)."""
    await ack_callback(callback)
    data = callback.data or ""
    if data.startswith(f"{Cb.SRC_NOTES}:"):
        await state.clear()
        source = Cb.parse_source(data, Cb.SRC_NOTES)
    else:
        resolved = await _resolve_saved_source(callback, state, Cb.SRC_SHOW_NOTES)
        source = resolved[1] if resolved is not None else None
    repo = repo_of(callback)
    if source and repo is not None:
        await show_source_screen(callback, state, repo, source)


@sources_router.message(NoteStates.wait_source, F.text)
async def got_new_source(message: types.Message, state: FSMContext) -> None:
    """
    Получили имя источника: сохраняем его как пустой источник-болванку.

    ID и TITLE появятся вместе с первой заметкой (``repo.create`` заполнит
    эту же строку), а сейчас пользователь видит источник в списке.
    """
    source = (message.text or "").strip()
    if not source:
        await status_message(message, buttons.SOURCE_NAME_EMPTY)
        return
    await state.clear()
    repo = repo_of(message)
    if repo is None:
        return
    user_id = write_user_id(message, repo)
    try:
        async with user_lock(user_id):
            added = await asyncio.to_thread(repo.add_source, source)
    except ValueError as e:
        await status_message(message, buttons.WARNING.format(error=e))
        return
    except Exception as e:
        await send_error_message(message, e)
        return
    template = buttons.SOURCE_ADDED if added else buttons.SOURCE_EXISTS
    text = template.format(source=escape_html(source))
    await status_message(message, text)
    await show_sources_manage(message, state)


@sources_router.callback_query(F.data == Cb.MENU_SOURCES)
async def cb_manage_sources(callback: types.CallbackQuery, state: FSMContext) -> None:
    """«🗂 Sources»: нумерованный список источников."""
    await ack_callback(callback)
    await show_sources_manage(callback, state)


async def show_source_screen(
    event: types.Message | types.CallbackQuery,
    state: FSMContext | None,
    repo: NoteRepository,
    source: str,
    edit: bool = False,
    status_filter: str = "",
) -> None:
    """
    Единый экран источника: заметки номерами и все действия над источником.

    Один и тот же экран открывают номер в «🗂 Sources», «⬅️ Back» из карточки
    заметки и возврат после переименования — без промежуточных списков.
    Актуальный список источников перечитывается здесь: FSM может быть пустым
    после рестарта или поиска, а в callback_data едет только номер.

    Заметки выводятся целиком (без обрезки до ``PAGE_SIZE``): длинный текст
    режется на части ``send_parts`` по лимиту Telegram. Внизу — подсказка,
    что заметку можно открыть номером из чата.
    ``edit`` перерисовывает текущее сообщение вместо отправки нового.
    ``status_filter`` ограничивает список одним статусом; фильтр задают
    кнопки на экране (slug ``in_progress`` или канонический ``In progress``),
    а заголовок экрана показывает выбранный статус.
    """
    filtered = normalize_status(status_from_slug(status_filter) or status_filter)
    try:
        sources, notes, headers = await asyncio.to_thread(
            repo.source_screen_data, source
        )
        counts = (
            await asyncio.to_thread(repo.list_sources_with_counts)
            if state is not None
            else []
        )
    except Exception as e:
        await send_error_message(event, e)
        return
    index = _index_in(sources, source)
    if index is None:
        await show_main_menu(event, buttons.SOURCE_LOST, keyboards.back_to_main())
        return
    has_status = has_any_status(notes, headers)
    shown = [note for note in notes if matches_status(headers, note.values, filtered)]
    note_ids = [note.note_id for note in shown]
    if state is not None:
        await _remember_source_screen(
            state, sources, counts, source, len(notes), note_ids
        )
    text = _source_screen_text(source, shown, headers, status=filtered)
    if shown:
        text = text + "\n\n" + buttons.SOURCE_NOTES_NUMBER_HINT
    await render_or_send(
        event,
        text,
        keyboards.source_actions(index, note_ids, source, has_status=has_status),
        edit=edit,
    )


async def _remember_source_screen(
    state: FSMContext,
    sources: list[str],
    counts: list[tuple[str, int]],
    source: str,
    note_count: int,
    note_ids: list[str],
) -> None:
    """Сохраняет список источников, их счётчики и номера текущих заметок."""
    count_by_source = {source_key(saved): count for saved, count in counts}
    count_by_source[source_key(source)] = note_count
    await state.update_data(
        source_list=sources,
        source_counts=[count_by_source.get(source_key(saved), 0) for saved in sources],
        # Номер из чата сохраняет соответствие с полным списком заметок.
        source_note_ids=note_ids,
    )


def _index_in(sources: list[str], source: str) -> int | None:
    """Номер источника в списке (без учёта регистра и пробелов)."""
    wanted = source_key(source)
    for index, saved in enumerate(sources):
        if source_key(saved) == wanted:
            return index
    return None


def _source_screen_text(
    source: str, notes: list[Note], headers: list[str], status: str = ""
) -> str:
    """Заголовок источника и нумерованный список всех его заметок.

    Нумерация сквозная (1..N) и совпадает с порядком ``source_note_ids``,
    поэтому номер из чата открывает именно ту заметку. У заметок со
    статусом перед названием — значок (🗓 ⏳ ✅ ❌); строка ``Status:`` —
    только на отсфильтрованном экране.
    """
    head = buttons.SOURCE_MANAGE_PROMPT.format(source=escape_html(source))
    if status:
        head += "\n" + buttons.STATUS_FILTER_PROMPT.format(
            status=f"{status_icon(status)} {escape_html(status)}"
        )
    if not notes:
        return with_min_width(head)
    lines = _numbered_lines(
        [note_title(note, headers) for note in notes],
        icons=[note_status_icon(headers, note.values) for note in notes],
    )
    return head + "\n" + "\n".join(lines)


@sources_router.callback_query(F.data.startswith(f"{Cb.SRC_MANAGE}:"))
async def cb_source_manage(callback: types.CallbackQuery, state: FSMContext) -> None:
    """Нажатие на номер: заметки источника — сразу номерами и действиями."""
    await ack_callback(callback)
    resolved = await _resolve_saved_source(callback, state, Cb.SRC_MANAGE)
    if resolved is None:
        return
    _, source, _ = resolved
    repo = repo_of(callback)
    if repo is None:
        return
    await show_source_screen(callback, state, repo, source)


def _notes_digest(repo: NoteRepository, notes: list[Note]) -> list[str]:
    """Готовые карточки заметок: только поля, без ID/SCREEN и распорок."""
    headers = repo.headers()
    return [
        "\n".join(note_card_lines(headers, note.values, spacer=False)) for note in notes
    ]


async def _send_all_notes(
    event: types.Message | types.CallbackQuery,
    state: FSMContext,
    repo: NoteRepository,
    index: int,
    source: str,
    edit: bool = False,
    status_filter: str = "",
) -> None:
    """Заметки источника с полным содержанием — все сразу, без обрезки.

    Длинный текст безопасно режется на части по лимиту Telegram (``send_parts``
    внутри ``render_or_send``): кнопки возврата — только на последней части.
    ``status_filter`` оставляет заметки одного статуса; номер и значок
    статуса считаются по этому списку (с 1).
    """
    filtered = normalize_status(status_from_slug(status_filter) or status_filter)
    headers = await asyncio.to_thread(repo.headers)
    all_notes = await asyncio.to_thread(repo.list_by_source, source)
    notes = [
        note for note in all_notes if matches_status(headers, note.values, filtered)
    ]
    note_ids = [note.note_id for note in notes]
    await state.update_data(source_note_ids=note_ids)
    if not notes:
        await show_main_menu(
            event,
            buttons.NO_NOTES.format(source=escape_html(source)),
            keyboards.source_notes_back(index),
        )
        return
    cards = await asyncio.to_thread(_notes_digest, repo, notes)
    icons = [note_status_icon(headers, note.values) for note in notes]
    text = (
        notes_digest_text(source, len(notes), cards, status_icons=icons)
        + "\n\n"
        + buttons.SOURCE_NOTES_NUMBER_HINT
    )
    markup = keyboards.source_notes_back(index, note_ids, source)
    await render_or_send(event, text, markup, edit=edit)


@sources_router.callback_query(F.data.startswith(f"{Cb.SRC_STATUS_FILTER}:"))
async def cb_source_status_filter(
    callback: types.CallbackQuery, state: FSMContext
) -> None:
    """Фильтр статуса на экране источника: перерисовывает тот же экран.

    «All» сбрасывает фильтр и показывает все заметки; любой другой статус
    оставляет только заметки с ним. Имя источника берётся из FSM (или из
    таблицы): в callback_data едет только номер источника.
    """
    await ack_callback(callback)
    parsed = Cb.parse_source_status_filter(callback.data or "")
    if parsed is None:
        return
    index, slug = parsed
    repo = repo_of(callback)
    if repo is None:
        return
    source = await _page_source(callback, state, repo, index)
    if source is None:
        return
    # В callback_data едет slug (``in_progress``), а фильтру нужен канонический
    # статус (``In progress``): иначе normalize_status вернёт пусто и экран
    # покажет все заметки, будто фильтра нет.
    wanted = "" if slug == "all" else status_from_slug(slug)
    if slug != "all" and not wanted:
        return
    try:
        await show_source_screen(
            callback,
            state,
            repo,
            source,
            edit=True,
            status_filter=wanted,
        )
    except Exception as e:
        await send_error_message(callback, e)


@sources_router.callback_query(F.data.startswith(f"{Cb.SRC_ALL_NOTES}:"))
async def cb_source_all_notes(callback: types.CallbackQuery, state: FSMContext) -> None:
    """«📖 Show all notes»: полное содержимое всех заметок источника."""
    await ack_callback(callback)
    resolved = await _resolve_saved_source(callback, state, Cb.SRC_ALL_NOTES)
    if resolved is None:
        return
    index, source, _ = resolved
    repo = repo_of(callback)
    if repo is None:
        return
    try:
        await _send_all_notes(callback, state, repo, index, source)
    except Exception as e:
        await send_error_message(callback, e)


@sources_router.callback_query(F.data.startswith(f"{Cb.SRC_PAGE}:"))
async def cb_source_page(callback: types.CallbackQuery, state: FSMContext) -> None:
    """Совместимость: старые сообщения с «◀️ 1–40» / «41–48 ▶️».

    Экран теперь показывает все заметки сразу, поэтому кнопка просто
    перерисовывает тот же экран целиком (режим выбирает, какой именно).
    """
    await ack_callback(callback)
    parsed = Cb.parse_source_page(callback.data or "", Cb.SRC_PAGE)
    if parsed is None:
        return
    index, _, mode = parsed
    repo = repo_of(callback)
    if repo is None:
        return
    source = await _page_source(callback, state, repo, index)
    if source is None:
        return
    try:
        if mode == "a":
            await _send_all_notes(callback, state, repo, index, source, edit=True)
        else:
            await show_source_screen(callback, state, repo, source, edit=True)
    except Exception as e:
        await send_error_message(callback, e)


@sources_router.callback_query(F.data.startswith(f"{Cb.SRC_NEW_NOTE}:"))
async def cb_source_new_note(callback: types.CallbackQuery, state: FSMContext) -> None:
    """«➕ Add note»: сразу к имени заметки для выбранного источника."""
    await ack_callback(callback)
    resolved = await _resolve_saved_source(callback, state, Cb.SRC_NEW_NOTE)
    if resolved is None:
        return
    _, source, _ = resolved
    await ask_note_title(callback, state, source)


@sources_router.callback_query(F.data.startswith(f"{Cb.SRC_RENAME}:"))
async def cb_source_rename(callback: types.CallbackQuery, state: FSMContext) -> None:
    """«✏️ Rename»: запрашиваем новое имя источника."""
    await ack_callback(callback)
    resolved = await _resolve_saved_source(callback, state, Cb.SRC_RENAME)
    if resolved is None:
        return
    _, source, count = resolved
    await state.update_data(source=source)
    await state.set_state(NoteStates.wait_source_name)
    await show_main_menu(
        callback,
        buttons.SOURCE_RENAME_PROMPT.format(source=escape_html(source), count=count),
        keyboards.new_source_cancel(),
    )


def _source_note_count(source: str, counts: list[tuple[str, int]]) -> int:
    """Количество заметок источника в готовом списке (SOURCE без регистра)."""
    wanted = source_key(source)
    for saved, count in counts:
        if source_key(saved) == wanted:
            return count
    return 0


async def _go_to_renamed_source(
    message: types.Message,
    repo: NoteRepository,
    state: FSMContext,
    new_source: str,
) -> None:
    """Список источников в FSM + единый экран источника нового имени."""
    counts = await asyncio.to_thread(repo.list_sources_with_counts)
    if not new_source or not _source_note_count(new_source, counts):
        await show_sources_manage(event=message, repo=repo, state=state)
        return
    await show_source_screen(message, state, repo, new_source)


@sources_router.message(NoteStates.wait_source_name, F.text)
async def got_renamed_source(message: types.Message, state: FSMContext) -> None:
    """Новое имя источника: переименовываем все его заметки."""
    data = await state.get_data()
    old_source = str(data.get("source", "")).strip()
    new_source = (message.text or "").strip()
    await state.clear()
    repo = repo_of(message)
    if repo is None:
        return
    if not old_source:
        await status_message(message, buttons.SOURCE_LOST)
        await show_sources_manage(event=message, repo=repo, state=state)
        return
    if not new_source:
        await status_message(message, buttons.SOURCE_NAME_EMPTY)
        await show_sources_manage(event=message, repo=repo, state=state)
        return
    user_id = write_user_id(message, repo)
    try:
        async with user_lock(user_id):
            updated = await asyncio.to_thread(
                repo.rename_source, old_source, new_source
            )
    except ValueError as e:
        await status_message(message, buttons.WARNING.format(error=e))
        await show_sources_manage(event=message, repo=repo, state=state)
        return
    except Exception as e:
        await send_error_message(message, e)
        return
    await status_message(message, buttons.SOURCE_RENAMED.format(count=updated))
    try:
        # Общий экран «🗂 Sources» отдельным сообщением не шлём: список
        # источников обновляем в FSM и сразу открываем заметки нового имени.
        await _go_to_renamed_source(message, repo, state, new_source)
    except Exception as e:
        # Переименование уже прошло — об ошибке списка сообщаем, а не падаем
        await send_error_message(message, e)


@sources_router.callback_query(F.data.startswith(f"{Cb.SRC_DEL}:"))
async def cb_source_delete(callback: types.CallbackQuery, state: FSMContext) -> None:
    """«🗑 Delete»: подтверждение с количеством удаляемых заметок."""
    await ack_callback(callback)
    resolved = await _resolve_saved_source(callback, state, Cb.SRC_DEL)
    if resolved is None:
        return
    _, source, _ = resolved
    repo = repo_of(callback)
    if repo is None:
        return
    try:
        counts = await asyncio.to_thread(repo.list_sources_with_counts)
    except Exception as e:
        await send_error_message(callback, e)
        return
    index = _index_in([name for name, _ in counts], source)
    if index is None:
        await alert(callback, buttons.SOURCE_LOST)
        return
    source, count = counts[index]
    await _remember_source_list(state, counts)
    confirm = buttons.SOURCE_DELETE_CONFIRM.format(
        source=escape_html(source), count=count
    )
    await show_main_menu(
        callback, with_min_width(confirm), keyboards.source_delete_confirm(index)
    )


@sources_router.callback_query(F.data.startswith(f"{Cb.SRC_DEL_CONFIRM}:"))
async def cb_source_delete_confirm(
    callback: types.CallbackQuery, state: FSMContext
) -> None:
    """«✅ Yes, delete»: удаляет источник со всеми его заметками."""
    await ack_callback(callback)
    resolved = await _resolve_saved_source(callback, state, Cb.SRC_DEL_CONFIRM)
    if resolved is None:
        return
    _, source, _ = resolved
    repo = repo_of(callback)
    if repo is None:
        return
    user_id = write_user_id(callback, repo)
    try:
        async with user_lock(user_id):
            deleted = await asyncio.to_thread(repo.delete_source, source)
    except Exception as e:
        await send_error_message(callback, e)
        return
    await status_message(callback, buttons.SOURCE_DELETED.format(count=deleted))
    await show_sources_manage(callback, state)


__all__ = [
    "show_source_screen",
    "show_sources_manage",
    "sources_router",
]
