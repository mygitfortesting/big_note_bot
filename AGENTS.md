# AGENTS.md — правила проекта `Big Note Bot` (`@big_note_bot`)

Telegram-бот заметок: `Python 3.13`, `aiogram 3.x`, `gspread`, `openai`.

## 1. Правила работы
- **Не запускать команды в терминале** (`pytest`, `ruff`, `mypy`, `pip`, `git`, `pre-commit`) — проверки запускает пользователь. После правки тестов указать команду: `pytest tests -m "not integration" -q`.
- Правки точечные (in-place), только в запрошенных файлах. Не менять структуру папок, не трогать `.venv` и `.git`, не создавать временные скрипты.

## 2. Карта модулей
- `bot.py` — общие команды (`/start`, `/help`, `/table`), парная точка входа `sync_notes` (`/refresh` + `🔄 Sync` одним хендлером с двумя декораторами; `sync_table`: `invalidate_cache(user_id_of(event))` + прогрев, одно сообщение `SYNCED`), хелперы `_start_session` / `_ack_and_hide` / `_require_admin`, сборка роутеров (`register_routers`) и запуск (`_start_health_server` ➔ `_setup_bot` ➔ `_run_polling`).
- `config.py` — `.env`, `Bot`/`Dispatcher`, доступ к Sheets (`notes_sheet_name`, `setup_user_sheets`), настройки AI-каскада: `ai_api_key`/`ai_base_url` (Google AI Studio, `DEFAULT_AI_BASE_URL`), `ai_model` (`AI_MODEL`, по умолчанию пусто = встроенный список моделей), `backup_ai_*` (OpenRouter), `backup2_ai_*` (Cohere), `has_ai_key()` (хотя бы один ключ).
- `services/sheets.py` — единственный слой `gspread`: `SheetCache` (TTL 300 с, фоллбэк на stale при 429), `NoteRepository` (в т.ч. `get_ai_prompt`), `ColumnService`.
- `services/ai_parser.py` — разбор сообщения в `AiNoteDraft`: `fetch_page` (ссылка, таймаут 10 с, SSRF-защита `_is_safe_public_url`: только `http`/`https` и публичные IP, `allow_redirects=False` + ручные редиректы с проверкой каждого адреса, не больше 3), `extract_json`, `system_prompt` из шапки листа + `AI_PROMT`, `field_headers`, `draft_fields`, `AiVisionError`. Клиент модели инъектируется. Каскад `AiProvider` (Google AI Studio ➔ OpenRouter ➔ Cohere) и списки `DEFAULT_FALLBACK_MODELS` / `DEFAULT_VISION_MODELS` / `DEFAULT_BACKUP*`: шаг = одна модель; `_is_retryable` — ошибка API (`404`, `401`, `400`, `429`, `5xx`, таймаут, сеть), а также `RuntimeError`, в тексте которого есть HTTP-статус недоступности или `timeout` (фейки тестов и обёртки провайдеров) ➔ предупреждение в лог + следующий шаг; невалидный JSON для не-ссылки ➔ тоже следующий шаг. Сработавшая пара пишется в `draft.model_name` (`"<провайдер>/<модель>"`). Фото — только Google (`DEFAULT_VISION_MODELS`). Ссылка без JSON от модели -> `_link_draft` (URL в `title` и в колонку `URL`, `model_name` пустой), для текста — последняя ошибка `AiDraftError` с началом ответа (`RAW_PREVIEW_LIMIT`).
- `services/callback.py` — реестр `Cmd`/`Cb` (в списках индексы или короткие `note_id`: лимит 64 байта). Имя источника всегда едет в хвосте `prefix:<note_id>:<source>` и разбирается через `split(":", maxsplit)` — двоеточия внутри не режутся.
- `services/buttons.py`, `services/keyboards.py` — тексты и `InlineKeyboardMarkup` (`_rows` проверяет `per_row >= 1`).
- `services/telegram_io.py` — вывод в Telegram (`show_main_menu`, `status_message`, `send_parts`, `send_error_message`, `alert`) и `user_lock(user_id)`.
- `services/text_utils.py` — `escape_html`, `code_list` (список в `<code>`), `split_messages`, `note_card_text`, `with_min_width`.
- `handlers/` — `notes_handler.py` (публичный API пакета, карточка, поиск, удаление), `wizard_handler.py` (мастер заметки: `start_add_note` = `/add_note` + `➕ Add note`, `start_add_source` = `/add_source` + `🆕 Add source`), `sources_handler.py` (источники: единый `show_source_screen` для номера в «🗂 Sources», `⬅️ Back` и переименования), `ai_note_handler.py` (✨ AI Note: `start_ai_note` = `/ai_note` + `✨ AI Note`, `AiStates`, черновик, сохранение), `columns_handler.py` (колонки), `notes_common.py` (единственное место общих хелперов хендлеров: `NoteStates`, `NoteContext`, `repo_of`, `column_service_of`, `write_user_id` — ключ `user_lock` через `owner.user_id`, `open_main_menu` — сборка главного меню, `render_or_send` — `edit_text` или новое сообщение). Хендлеры не обращаются к приватным полям сервисов (`_user_id`, `_persist_sorted`): только `user_id` и `replace_rows`.
- Порядок роутеров: общие команды ➔ ✨ AI Note ➔ заметки ➔ колонки. `ai_router` подключается только в `bot.register_routers`.
- Парные точки входа (слэш-команда + inline-кнопка) — один хендлер с двумя декораторами и `event: types.Message | types.CallbackQuery`; для callback — `await ack_callback(event)` в начале. Не объединять `cb_add_ai_source` (у него своё состояние `AiStates.wait_message`).

## 3. Инварианты
- **Колонки:** `ID | SOURCE | TITLE | DESCRIPTION | URL | SCREEN | [пользовательские...] | COMMENT`.
- `ID`, `SOURCE`, `TITLE` (первые 3) и `COMMENT` (последняя) нельзя удалить, переименовать или сдвинуть; `SCREEN` нельзя удалить. Новые колонки — перед `COMMENT`.
- Лист отсортирован по `SOURCE` ➔ `TITLE` (без учёта регистра). В именах источников двоеточие `:` **разрешено**: запрещено только пустое имя (`add_source`/`rename_source`).
- Правка `SOURCE` в карточке: `buttons.EDIT_SOURCE_PROMPT` + список существующих источников в `<code>` (`repo.list_sources`), `-` не очищает SOURCE (только `buttons.EDIT_SOURCE_EMPTY`).
- Любая правка ячейки показывает текущее значение (`buttons.EDIT_FIELD_CURRENT`, `Current: <code>...</code>`) через `NoteContext.current_value`; пустая ячейка и `-`/`—` строку не выводят.
- В `SCREEN` хранится только `file_id` фото; карточка показывает лишь заполненные поля (без пустых, `-`, `—`, `ID`, `SCREEN`).
- Удаление заметки — через подтверждение (`Cb.NOTE_DEL_ASK` ➔ `Cb.NOTE_DEL`).
- Экран источника один (`keyboards.source_actions`: `📖 Show all notes`, `➕ Add note`, `✏️ Edit source`, `🗑 Delete source`); его открывают номер в «🗂 Sources», `⬅️ Back` из карточки и переименование. Список источников берётся из таблицы, а не только из FSM (`source_list` дописывается при показе).
- Все заметки источника выводятся в тексте целиком (`show_source_screen`, «📖 Show all notes») номерами `1..N` — без обрезки до `PAGE_SIZE`, кнопок-номеров и пагинации; внизу подсказка `source_note_ids` (`buttons.SOURCE_NOTES_NUMBER_HINT`), а полный список ID лежит в `FSMContext.source_note_ids` и открывает заметку по номеру из чата. Длинный текст режется `send_parts`/`split_messages`.
- Кэш: любая запись через бота его инвалидирует; ручные правки видны только после `🔄 Sync` / `/refresh` (`invalidate_cache` + прогрев).

## 4. ✨ AI Note
- Трёхступенчатая схема: **Google AI Studio ➔ резерв OpenRouter ➔ резерв Cohere** (``AI_API_KEY` ➔ `BACKUP_AI_API_KEY` ➔ `BACKUP2_AI_API_KEY`). Ступень без ключа пропускается; `has_ai_key()` = хотя бы один ключ — иначе бот работает штатно, а кнопка объясняет, что ключ не настроен.
- Внутри Google перебираются модели: `AI_MODEL` (`a,b`) — первыми, затем встроенный `DEFAULT_FALLBACK_MODELS` (`split_models` склеивает оба списка без дублей, а не заменяет один другим); Cohere — `DEFAULT_BACKUP2_MODELS`. Клиенты — синхронный `OpenAI(..., max_retries=0, timeout=MODEL_TIMEOUT)`: `parse` вызывается из `ai_note_handler` в потоке (`asyncio.to_thread`).
- Общий бюджет каскада — `CASCADE_TIMEOUT = 60.0` с: `parse` засекает `deadline = time.monotonic() + CASCADE_TIMEOUT`, передаёт в SDK `timeout=min(MODEL_TIMEOUT, remaining)` и при `remaining <= 0` прекращает перебор (отдаёт последнюю ошибку или черновик ссылки).
- Фото (`image is not None`) разбирает только Google AI Studio (`DEFAULT_VISION_MODELS`); в резервы фото не уходит. Никто не прочитал фото — `AiVisionError` ➔ подсказка `AI_NO_VISION` (сменить `AI_MODEL`).
- Сработавшая пара хранится в `AiNoteDraft.model_name` и выводится в предпросмотре подписью `buttons.AI_MODEL_LABEL` (`🤖 <i>Model: ...</i>`); у ссылки-заглушки `model_name` пустой и подпись не выводится.
- Схема полей (промпт, предпросмотр, запись) строится из `repo.headers()`: всё кроме `ID`, `SOURCE`, `TITLE`, `SCREEN`, `COMMENT`; переименованная `SCREEN` узнаётся через `screen_slot_index`. Служебные имена в коде не зашивать.
- Кастомные правила — строка `AI_PROMT` на листе (текст из первой непустой колонки после `TITLE`), читается через `get_ai_prompt`.
- Черновик: `✅ Save`, `🗂 Change source`, `✏️ Edit title`, `✖️ Cancel`; запись — `NoteRepository.create` под `user_lock(user_id)`.
- Язык по умолчанию — русский (`DEFAULT_LANGUAGE` в `system_prompt`): бренды/ссылки/цифры не переводятся, строка `AI_PROMT` может переопределить язык.
- Промпт запрещает извинения и «нет доступа к ссылке»: даже голый URL без текста страницы модель обязана вернуть JSON (`url`, заголовок из домена/пути). Блокирующие парсинг ссылки (`lnkd.in`, LinkedIn) не валят сценарий: `parse` логирует ответ и возвращает базовый черновик ссылки.

## 5. Стандарты кода и тестов
- `ruff` (`line-length = 88`, `E,F,I,W`), `ruff format`, `mypy` без ошибок (`tests/` исключён).
- Ввод экранируется через `escape_html`; длинные сообщения — `send_parts`.
- Пользовательские тексты (подсказки, алерты, подтверждения) — только константы `services/buttons.py`, тексты кнопок и `callback_data` — только `buttons`/`Cb`. Списки в `<code>` собирает `text_utils.code_list`.
- Импорты полными именами (`from services import buttons`), константы без префиксов (`buttons.ADD_NOTE`).
- Тесты офлайн на `FakeSheet`/`FakeMessage`; фикстуры и хелперы (`use_repo`, `use_service`, `callback`, `flat`, `message`) — только из `tests.conftest`; повторяющиеся кейсы — `@pytest.mark.parametrize`; `TEST.md` обновляется вместе с тестами.
