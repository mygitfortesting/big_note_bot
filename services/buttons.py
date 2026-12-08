"""Тексты кнопок, подписей и подсказок Big Note Bot."""

# --- Команды, зарегистрированные в Telegram (set_my_commands) ---
START = "📱 Open the main menu!"
HELP = "❓ Help"
ADD_SOURCE = "🆕 Add source"
ADD_NOTE = "➕ Add note"
OPEN_TABLE = "🪎 Open Table"

# --- Кнопки главного меню ---
COLUMNS = "📊 Columns"
SOURCES = "🗂 Sources"
AI_NOTE = "✨ AI Note"
#: «🔄 Sync» — принудительно перечитать таблицу (после ручных правок).
SYNC = "🔄 Sync"

# --- Кнопки навигации и карточки ---
BACK = "⬅️ Back"
TO_MAIN = "🏠 Main menu"
CANCEL = "✖️ Cancel"
NEW_SOURCE = "➕ New source"
EDIT_FIELD = "✏️ Edit field"
PHOTO = "🖼 Picture"
DELETE_NOTE = "🗑 Delete"
PREV_NOTE = "◀️ Previous Note"
NEXT_NOTE = "Next Note ▶️"
ADD_COLUMN = "➕ Add column"
RENAME_SOURCE = "✏️ Edit source"
DELETE_SOURCE = "🗑 Delete source"
CONFIRM_DELETE = "✅ Yes, delete"
#: Подписи действий над колонками — короче, чтобы влезали в ряд с меню.
RENAME_COLUMN_SHORT = "✏️ Rename"
DELETE_COLUMN_SHORT = "🗑 Delete"
#: Экран источника: все заметки сразу с полным содержанием.
SHOW_ALL_NOTES = "📖 Show all notes"

# --- Статусы заметок ---
STATUS_PLAN = "Plan"
STATUS_PLAN_ICON = "🗓"
STATUS_IN_PROGRESS = "Doing"
STATUS_IN_PROGRESS_ICON = "🛶"
STATUS_DONE = "Done"
STATUS_DONE_ICON = "✅"
STATUS_FAIL = "Fail"
STATUS_FAIL_ICON = "❌"
#: Маркер выбранного статуса в клавиатуре карточки.
STATUS_SELECTED_ICON = "✓"
STATUS_PLAN_BUTTON = f"{STATUS_PLAN_ICON} {STATUS_PLAN}"
STATUS_IN_PROGRESS_BUTTON = f"{STATUS_IN_PROGRESS_ICON} {STATUS_IN_PROGRESS}"
STATUS_DONE_BUTTON = f"{STATUS_DONE_ICON} {STATUS_DONE}"
STATUS_FAIL_BUTTON = f"{STATUS_FAIL_ICON} {STATUS_FAIL}"
CLEAR_STATUS = "Clear status"
STATUS_FILTER_ALL = "All"
STATUS_CARD_LABEL = "{icon} <b>{status}</b>"
#: Отсфильтрованный экран источника: показывает выбранный статус.
STATUS_FILTER_PROMPT = "🔎 <b>Status:</b> {status}"

# --- Мастер заполнения новой заметки ---
#: «⏭ Next» — следующая колонка, «💚 End» — оставить как есть.
NEXT_FIELD = "⏭ Next Field"
DONE_NOTE = "💚 End"
#: «➕ Add another note» — снова TITLE для того же источника.
ADD_ANOTHER_NOTE = "➕ Add another note"

# --- ✨ AI Note: черновик из скриншота, ссылки или текста ---
#: Кнопки предпросмотра черновика.
AI_SAVE = "✅ Save"
AI_CHANGE_SOURCE = "🗂 Change source"
AI_EDIT_TITLE = "✏️ Edit title"

AI_NOTE_PROMPT = (
    "✨ <b>AI Note</b>\n\n"
    "Send a screenshot, a link or forwarded text — "
    "I will turn it into a note draft:"
)
AI_ANALYZING = "✨ Analyzing..."
AI_DRAFT_PROMPT = "✨ <b>AI Draft</b>\n\nCheck the fields and save the note:"
#: Подпись предпросмотра: какая ступень каскада собрала черновик.
AI_MODEL_LABEL = "🤖 <i>Model: {model}</i>"
AI_DRAFT_EMPTY = "⚠️ Could not build a draft. Send another message."
AI_NO_KEY = (
    "🔑 AI is not configured: <code>AI_API_KEY</code> is missing.\n"
    "Ask the bot owner to set it, or use <b>➕ Add note</b>."
)
AI_FAILED = "⚠️ AI could not parse this message. Please try again."
#: Модель из AI_MODEL не умеет смотреть картинки — просим Vision-модель.
AI_NO_VISION = (
    "🖼 No AI model could read this image.\n"
    "Please set a <b>Vision</b> model in <code>AI_MODEL</code>, "
    "or send the note as text or a link."
)
AI_TITLE_PROMPT = (
    "✏️ <b>AI draft title</b>\n\n"
    "Current: <b>{title}</b>\nWrite the new note <b>TITLE</b>:"
)
AI_TITLE_EMPTY = "⚠️ Title must not be empty."

# --- Тексты ---
TABLE_LINK_PROMPT = (
    "📊 <b>Google Sheets database</b>\n"
    "Press the button below to open it in your browser or app:"
)

ADMIN_ONLY = "🔒 This section is available to the bot owner only."

MAIN_MENU_PROMPT = (
    "🏠 <b>Big Note Bot</b>\n\n"
    "Notes are stored by <b>source</b>. Choose an action below:"
)

NEW_NOTE_PROMPT = (
    "➕ <b>New note</b>\n\nChoose an existing <b>SOURCE</b> or add a new one:"
)

NEW_SOURCE_PROMPT = (
    "🗂 <b>Add a new source</b>\n{existing}Write a <b>NEW NAME</b> for the source:"
)

NOTE_TITLE_PROMPT = (
    "📝 <b>New note</b>\n\nSource: <b>{source}</b>\nWrite the new note <b>TITLE</b>:"
)

#: Шаг мастера: обычная текстовая колонка заметки.
WIZARD_FIELD_PROMPT = (
    "📝 <b>{name}</b>\n\n"
    "Field <b>{field}</b> — send the value (or <code>-</code> to skip it):"
)

#: Шаг мастера: колонка SCREEN — ждём фото.
WIZARD_SCREEN_PROMPT = (
    "🖼 <b>{name}</b>\n\n"
    "Field <b>SCREEN</b> — send a screenshot as a photo, "
    "or press <b>⏭ Next</b>:"
)

#: Шаг мастера: колонка STATUS — кнопки статусов и «Empty» (оставить пустым).
WIZARD_STATUS_PROMPT = (
    "🗓 <b>{name}</b>\n\n"
    "Field <b>STATUS</b> — pick a status, or send the value as text "
    "(or <code>-</code> to skip it):"
)
#: Оставить STATUS пустым и перейти к следующей колонке (НЕ статус ✅ Done).
STATUS_EMPTY_BUTTON = "Empty"

#: Прислали текст там, где ждали фото для SCREEN.
WIZARD_SCREEN_WRONG_TYPE = (
    "⚠️ Please send a photo, or press <b>⏭ Next</b> to skip <b>SCREEN</b>."
)

#: Прислали фото там, где ждали текст для обычной колонки.
WIZARD_FIELD_WRONG_TYPE = (
    "⚠️ Please send text for <b>{field}</b>, or press <b>⏭ Next</b> to skip it."
)

EDIT_FIELD_PROMPT = (
    "✏️ <b>{name}</b>\n\n"
    "Column: <b>{field}</b>{current}\n\n"
    "Send the new value (or <code>-</code> to clear it):"
)
#: Текущее значение ячейки: копируется тапом по <code>.
EDIT_FIELD_CURRENT = "\n\nCurrent: <code>{current}</code>"

#: Правка SOURCE: пустым источник быть не может, поэтому вместо «-» — список.
EDIT_SOURCE_PROMPT = (
    "✏️ <b>{name}</b>\n\n"
    "Column: <b>{field}</b>{current}\n\n"
    "Send the new source name{sources}"
)
#: Блок существующих источников: копируется тапом по <code>.
EDIT_SOURCE_LIST = "\n\nExisting sources:\n{sources}"
#: Отправили «-» (очистку) в колонку SOURCE.
EDIT_SOURCE_EMPTY = "⚠️ Source must not be empty. Send a source name:"

PHOTO_PROMPT = (
    "🖼 <b>{name}</b>\n\n"
    "Send a screenshot as a photo — it will be stored in <b>SCREEN</b>:"
)

SOURCES_MANAGE_PROMPT = (
    "🗂 <b>Sources</b>\n\nTap a number to rename or delete that source:"
)
SOURCE_MANAGE_PROMPT = "🗂 <b>{source}</b>\n\nChoose an action:"
SOURCE_RENAME_PROMPT = (
    "✏️ <b>Rename source</b> <code>{source}</code>\n\n"
    "Write the new source name (notes: <b>{count}</b>):"
)
SOURCE_RENAMED = "✅ Source renamed. Updated notes: <b>{count}</b>."
SOURCE_DELETE_CONFIRM = (
    "🗑 <b>Delete source</b> <b>{source}</b>?\n\n"
    "Notes that will be deleted: <b>{count}</b>. This cannot be undone."
)
SOURCE_DELETED = "🗑 Source deleted. Removed notes: <b>{count}</b>."
SOURCE_LOST = "⚠️ This source no longer exists. Open 🗂 Sources again."
SOURCE_ADDED = "✅ Source added: <code>{source}</code>"
SOURCE_EXISTS = "✅ Source already exists: <code>{source}</code>"
NO_SOURCES = (
    "📂 <b>Notes by source</b>\n\nNo sources yet. Add one with <b>➕ Add note</b>."
)
NO_NOTES = "📭 There are no notes in <b>{source}</b> yet."
SOURCE_NOTES_NUMBER_HINT = "💬 Send the number of a note in chat to open it."

NOTE_DELETED = "🗑 Note deleted."
NOTHING_FOUND = "🤷‍♂️ Nothing found for '{query}'. Try another name."
SEARCH_RESULTS = "🔎 <b>Found</b> — {count} note(s):"
NOTE_SAVED = "✅ Saved."
POSSIBLE_DUPLICATE = (
    "⚠️ This may duplicate <b>{title}</b> in <b>{source}</b>. The note was saved anyway."
)
PHOTO_SAVED = "✅ Screenshot saved to SCREEN."
SYNCED = "🔄 Synced with Google Sheets."

# --- Предупреждения и подсказки ---
#: Общая подсказка для ``ValueError`` сервисов (пустое имя и т.п.).
WARNING = "⚠️ {error}"
NOTE_NOT_FOUND = "⚠️ Note not found."
SOURCE_NAME_EMPTY = "⚠️ Source name must not be empty."
COLUMN_NAME_EMPTY = "⚠️ Column name must not be empty."
COLUMN_MISSING = "⚠️ This column no longer exists."
COLUMN_READ_ONLY = "🔒 This column is read-only."
COLUMN_FIXED = "🔒 {field} is a service column."
COLUMN_LOCKED = "🔒 {error}"
COLUMN_NOTHING_TO_REORDER = "⚠️ There is nothing to reorder yet."
SEND_TEXT = "⚠️ Please send text."
SEND_TEXT_FIELD = "⚠️ Please send text for this field."
SEND_PHOTO = "⚠️ Please send a photo."
SEND_PHOTO_SCREEN = "⚠️ Please send the screenshot as a photo."
SOURCE_LOST_START = "⚠️ Source is lost, start again."
DELETE_NOTE_PROMPT = "🗑 <b>Delete note</b> <b>{name}</b>?\n\nThis cannot be undone."
AI_CHANGE_SOURCE_PROMPT = "🗂 <b>Change source</b>\n\nCurrent: <b>{source}</b>"
AI_DEFAULT_SOURCE = "AI Notes"

COLUMNS_PROMPT = (
    "📋 <b>Columns</b>\n\n"
    "<code>ID</code>, <code>SOURCE</code>, <code>TITLE</code> are fixed first, "
    "<code>COMMENT</code> is always last. New columns are inserted before it."
)
COLUMN_ADD_PROMPT = "➕ <b>New column</b>\n\nWrite the column name:"
COLUMN_RENAME_PROMPT = "✏️ <b>Rename column</b> <b>{field}</b>\n\nSend the new name:"
COLUMN_VIEW_PROMPT = "📋 <b>Column: {field}</b>\n\nChoose an action:"

CHANGE_ORDER = "🔢 Change order"
COLUMN_ORDER_PROMPT = (
    "🔢 <b>Change column order</b>\n\n"
    "<b>ID</b>, <b>SOURCE</b>, <b>TITLE</b> stay first, <b>COMMENT</b> stays last."
)
COLUMN_ORDER_BAD_INPUT = (
    "⚠️ Send each number from {low} to {high} exactly once, "
    "separated by spaces (e.g. <code>{example}</code>)."
)
COLUMN_ORDER_SAVED = "✅ Column order updated."

HELP_TEXT = (
    "❓ <b>How to use the bot</b>\n"
    "<i>Everything is done with buttons — commands are optional.</i>\n\n"
    "<b>📝 Creating notes</b>\n"
    f"<b>{ADD_NOTE}</b> — pick a source or create a new one, set <b>TITLE</b> "
    f"and fill the columns step by step (<b>{NEXT_FIELD}</b>, <b>{DONE_NOTE}</b>, "
    f"<b>{ADD_ANOTHER_NOTE}</b>). On the <b>STATUS</b> step pick "
    f"{STATUS_PLAN_ICON} {STATUS_PLAN}, "
    f"{STATUS_IN_PROGRESS_ICON} {STATUS_IN_PROGRESS}, "
    f"{STATUS_DONE_ICON} {STATUS_DONE}, {STATUS_FAIL_ICON} {STATUS_FAIL} "
    "or <b>Empty</b> to leave it blank.\n"
    f"<b>{AI_NOTE}</b> — send a screenshot, a link or forwarded text: "
    f"the bot fills a draft, then <b>{NOTE_SAVED}</b>, change the source or edit "
    "the title. Possible duplicates are warned about but can still be saved.\n"
    f"<b>{ADD_SOURCE}</b> — create a source in advance: it appears with "
    "0 notes and is filled by its first note.\n\n"
    "<b>🗂 Browsing &amp; Editing</b>\n"
    f"<b>{SOURCES}</b> — numbered source list: open notes by number, "
    f"<b>{SHOW_ALL_NOTES}</b>, filter notes by status, add, rename or delete "
    "a source.\n"
    f"<b>{SEARCH_RESULTS}</b> — send a note <b>TITLE</b> as a chat message; "
    "if it does not match, contact columns are searched too.\n"
    f"In a note card: <b>{EDIT_FIELD}</b> changes any column "
    f"(<code>-</code> clears a cell), <b>{PHOTO}</b> stores "
    f"a photo in <b>SCREEN</b>, <b>{DELETE_NOTE}</b> removes the note; "
    f"status buttons set <b>{STATUS_PLAN}</b> {STATUS_PLAN_ICON}, "
    f"<b>{STATUS_IN_PROGRESS}</b> {STATUS_IN_PROGRESS_ICON}, "
    f"<b>{STATUS_DONE}</b> {STATUS_DONE_ICON} or "
    f"<b>{STATUS_FAIL}</b> {STATUS_FAIL_ICON} in the <b>STATUS</b> column "
    "(or clear the status); "
    f"<b>{PREV_NOTE}</b> / <b>{NEXT_NOTE}</b> move between notes "
    f"in the same source.\n\n"
    "<b>⚙️ Table &amp; Commands</b>\n"
    f"<b>{COLUMNS}</b> — add, rename, reorder or delete custom columns "
    "(<code>ID</code>, <code>SOURCE</code>, <code>TITLE</code> stay first, "
    "<code>COMMENT</code> stays last).\n"
    f"<b>{SYNC}</b> / <code>/refresh</code> — drop the cache and re-read the "
    "table right away (use it after editing cells in Google Sheets).\n"
    "<code>/table</code> — open the Google Sheets database.\n"
    "<code>/start</code> — main menu, <code>/help</code> — this guide."
)
