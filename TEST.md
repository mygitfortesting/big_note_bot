# TEST.md — реестр автотестов Big Note Bot

Все тесты работают офлайн: Google Sheets и Telegram заменены двойниками
(`tests/fakes.py`), данные создаются фабриками (`tests/factories.py`),
общие фикстуры (`use_repo`, `use_service`) и хелперы (`callback`, `flat`,
`message`) и тип фикстуры `UseRepo` лежат в `tests/conftest.py`.

Запуск:

```powershell
pytest tests -m "not integration" -q
```

---

## `tests/test_sheets_notes.py` — слой данных заметок и кэш

### Чистые функции

| Тест | Проверяемое правило |
| --- | --- |
| `test_column_letter` | Номер колонки переводится в букву Sheets: 1 → A, 27 → AA. |
| `test_pad_row_fills_short_rows` | Рваная строка добивается пустыми ячейками до ширины шапки. |

### Сортировка

| Тест | Проверяемое правило |
| --- | --- |
| `test_sort_orders_rows_by_source_then_title` | Шапка остаётся первой строкой; строки сортируются по SOURCE, затем по TITLE без учёта регистра и пробелов по краям; физический порядок совпадает со `list_notes()`, значения не переписываются. |
| `test_short_rows_are_padded_to_header_width` | Короткая строка не ломает сортировку и карточку. |

### Создание заметок

| Тест | Проверяемое правило |
| --- | --- |
| `test_create_adds_note_and_sorts` | `create` пишет заметку и пересортировывает лист. |
| `test_create_ids_are_unique` | Две заметки получают разные ID. |

### Источники

| Тест | Проверяемое правило |
| --- | --- |
| `test_list_sources_unique_sorted` | Источники уникальны и отсортированы без учёта регистра. |
| `test_list_by_source_sorted_by_title` | Заметки источника идут по TITLE без учёта регистра. |
| `test_list_notes_sorted_by_source_then_title` | Все заметки: сначала SOURCE, внутри — TITLE, без учёта регистра. |
| `test_note_sort_key_ignores_case_and_spaces` | Ключ порядка — `((source, title))` без регистра и лишних пробелов. |
| `test_find_by_title_follows_source_title_order` | Совпадения поиска тоже упорядочены по SOURCE, затем TITLE. |
| `test_find_by_title_or_contact_falls_back_to_contacts` | При отсутствии совпадения TITLE ищутся нормализованные телефоны и контакты из `CONTACT`, `CONTACTS` и профильных колонок. |
| `test_find_by_title_or_contact_keeps_title_priority` | Совпадение TITLE имеет приоритет над совпадением контактных данных. |
| `test_find_duplicates_matches_normalized_title_or_url` | Возможные дубли определяются по нормализованному TITLE в SOURCE и по нормализованному URL по листу. |
| `test_search_reuses_one_snapshot` | Поиск и формирование результатов используют один снимок листа, не выполняя повторное чтение. |
| `test_source_screen_data_reuses_one_snapshot` | Источники, заметки и шапка для экрана источника вычисляются из одного снимка. |
| `test_sheet_cache_tracks_and_logs_counters` | Счётчики кэша учитывают hit/miss, fallback при 429, обновления и инвалидации; сводка попадает в лог. |
| `test_list_by_source_is_case_insensitive` | Регистр имени источника не мешает выборке. |
| `test_list_sources_with_counts` | Счётчик заметок по источникам не плодит дубликатов из-за регистра. |

### Поиск по названию

| Тест | Проверяемое правило |
| --- | --- |
| `test_find_by_title` | Поиск по TITLE: точное совпадение приоритетнее частичного; пустой запрос — ничего. |

### Автозаполнение ID

| Тест | Проверяемое правило |
| --- | --- |
| `test_manual_rows_get_generated_ids` | Ручные строки (SOURCE+TITLE без ID), одна и несколько (`parametrize`): ID записывается в колонку A, читается через `repo` и виден в `list_by_source` (кнопки работают). |
| `test_ensure_missing_ids_handles_batch_update_error` | Ошибка сети в `batch_update` не роняет чтение карточки. |
| `test_empty_row_gets_no_id` | Полностью пустая строка остаётся без ID. |

### Источник-болванка

| Тест | Проверяемое правило |
| --- | --- |
| `test_blank_source_lifecycle` | Цикл болванки: `add_source` создаёт строку с одним SOURCE (0 заметок, без ID/TITLE), болванка не попадает в `list_by_source`, `rename_source` и `delete_source` её переименовывают и удаляют вместе с источником. |
| `test_add_source_is_case_insensitive_and_idempotent` | Повторное добавление в другом регистре ничего не меняет. |
| `test_source_name_validation_rejects_empty_only` | Пустое имя — `ValueError`, а `:` в имени источника разрешён (`Resepies: Breakfast` создаётся и попадает в список). |
| `test_rename_source_keeps_colon_in_name` | Переименование в имя с `:` меняет все строки, а `list_by_source` находит по нему заметки. |
| `test_create_fills_blank_source_row` | Первая заметка заполняет болванку вместо дубликата. |

### Переименование и удаление источника

| Тест | Проверяемое правило |
| --- | --- |
| `test_rename_source_changes_all_rows_and_resorts` | `rename_source` меняет SOURCE во всех строках и пересортировывает лист. |
| `test_unknown_source_returns_zero` | Неизвестный источник: 0 переименованных заметок и 0 удалённых строк. |
| `test_delete_source_removes_only_its_rows` | `delete_source` удаляет строки только указанного источника. |

### Прочее и кэш

| Тест | Проверяемое правило |
| --- | --- |
| `test_delete_removes_row` | `delete` удаляет строку заметки, остальные остаются. |
| `test_prompt_row_is_not_a_note` | Служебная строка AI_PROMT не является заметкой. |
| `test_create_and_update_reuse_cached_snapshot` | `create`/`update_cell_at` правят кэш без повторного чтения листа. |
| `test_locate_rereads_sheet_when_cached_snapshot_is_stale` | ID нет в кэше, но есть в листе — `locate`/`get` перечитывают лист и находят заметку. |
| `test_locate_rereads_sheet_when_id_appears_in_new_sheet_object` | Ключ кэша стабилен: новый объект листа с тем же `title` видит те же данные. |

| `test_persist_sorted_updates_sheet_and_cache` | `replace_rows` пишет готовый снимок в лист (порядок берётся как есть) и обновляет кэш. |
| `test_append_note_fills_draft_fields_in_cached_snapshot` | ✨ AI Note: `_append_note` заполняет поля черновика (DESCRIPTION, SCREEN) в копии кэшированного снимка — без дополнительных чтений листа. |
| `test_add_source_updates_cache_without_redundant_reads` | `add_source` делает 1 чтение при пустом кэше и 0 при тёплом. |

---

## `tests/test_sheets_columns.py` — `ColumnService` и защита колонок

| Тест | Проверяемое правило |
| --- | --- |
| `test_protected_columns_cannot_be_deleted` | ID, SOURCE, TITLE и SCREEN удалить нельзя. |
| `test_comment_column_is_protected` | COMMENT — последняя защищённая колонка. |
| `test_status_column_sits_before_comment` | STATUS — последняя колонка перед COMMENT (ID, SOURCE, TITLE — в начале). |
| `test_status_column_cannot_be_deleted_or_renamed` | STATUS служебная: удалить и переименовать нельзя (`protected_columns`). |
| `test_new_column_goes_before_status` | Новая колонка PRICE вставляется перед STATUS в полной шапке; ID/SOURCE/TITLE остаются первыми, COMMENT — последним. |
| `test_reorder_keeps_status_before_comment` | Полный порядок с STATUS не перед COMMENT — `ValueError`; допустимая перестановка оставляет STATUS перед COMMENT. |
| `test_reorder_middle_keeps_status_outside_middle` | STATUS не входит в переставляемые (средние) колонки. |
| `test_comment_stays_last_after_reorder` | COMMENT остаётся последней после перестановки. |
| `test_leading_columns_cannot_be_renamed` | Служебные первые колонки нельзя переименовать. |
| `test_screen_can_be_renamed_but_not_deleted` | SCREEN переименовывается, но не удаляется: после переименования слот находится перед STATUS/COMMENT (`screen_slot_index`), а не по последней позиции перед COMMENT. |
| `test_user_column_can_be_renamed_and_deleted` | Пользовательскую колонку можно переименовать и удалить. |
| `test_reorder_rejects_moving_leading_columns` | Полный порядок не двигает ID, SOURCE, TITLE. |
| `test_reorder_keeps_data` | Перестановка колонок переносит данные вместе с шапкой. |
| `test_reorder_middle_rejects_bad_permutation` | Повторы и чужие номера отклоняются. |
| `test_reorder_middle_keeps_leading_and_comment` | Средние колонки меняются местами, служебные остаются на местах. |
| `test_screen_slot_index_resolution` | `screen_slot_index`: имя `SCREEN` ➔ позиция перед `COMMENT` (в т.ч. перед `STATUS`, и с пользовательской колонкой после неё) ➔ базовая позиция. |
| `test_protected_columns_accepts_cached_headers` | `protected_columns` может принимать уже прочитанные `headers`. |

---

## `tests/test_notes_card.py` — карточка, скриншот, поиск

### Карточка заметки

| Тест | Проверяемое правило |
| --- | --- |
| `test_card_lines_formatting` | Карточка: только заполненные поля, без прочерков, с экранированием HTML и пользовательскими колонками. |
| `test_card_fields_separated_by_blank_line` | Поля карточки разделены пустой строкой. |
| `test_note_status_normalization` | `parametrize`: значения и значки из `buttons.STATUS_*` / `buttons.STATUS_*_ICON` нормализуются без учёта регистра и пробелов; legacy-значение `"in progress"` читается как `buttons.STATUS_IN_PROGRESS`; `""`, `-`, `—`, `Empty` и неизвестный текст статусом не считаются. |
| `test_card_shows_filled_status_on_top` | Заполненный статус — первым блоком карточки (`значок <b>Status</b>`), затем TITLE; отдельной строки `STATUS:` нет. |
| `test_card_hides_empty_status` | Пустой/сброшенный статус (`""`, `-`, `—`, `Empty`, пробелы) не выводится ни значком, ни строкой. |
| `test_card_with_status_offers_clear_button` | Заполненный статус добавляет «Clear status» (`Cb.note_status_clear`). |
| `test_card_status_row_single_row_with_check` | `parametrize`: заполненный статус (включая legacy-значение `"in progress"`) собирает ряд статусов **в один ряд** из четырёх кнопок с отметкой `✓` у выбранного статуса. |
| `test_card_status_button_writes_status` | `parametrize`: кнопки `plan`/`in_progress`/`done`/`fail` пишут канонический статус в `STATUS` под `user_lock` и перерисовывают **существующее** сообщение через `edit_text` (без нового сообщения), `Clear status` появляется. |
| `test_clear_status_empties_cell` | «Clear status» очищает `STATUS` и правит карточку на месте (`edit_text`): статус исчезает, кнопка сброса пропадает, новое сообщение не отправляется. |
| `test_status_button_edits_caption_of_photo_card` | Карточка с фото: смена статуса правит подпись существующего фото через `edit_caption` (без `answer_photo`), `Clear status` появляется. |
| `test_note_context_editable_columns_exclude_id_and_screen` | Текстовая правка недоступна для ID и SCREEN. |
| `test_note_context_reads_screen_file_id` | file_id скриншота читается из SCREEN. |
| `test_note_card_buttons` | Основные действия карточки (Edit field, Delete, Photo) без блока статусов: заметка без статуса не показывает ни ряд статусов, ни «Clear status»; «✏️ Edit field» открывает меню колонок, «⬅️ Back» ведёт по `Cb.note_back(note_id)` (без источника — Cancel). |
| `test_note_card_neighbor_buttons_only_show_available_directions` | Навигация по соседним заметкам показывается только в доступных направлениях; на краях списка нет перехода по кругу, для единственной заметки кнопок нет. |
| `test_note_neighbor_navigation_uses_sorted_source_with_colon` | Предыдущая/следующая заметки выбираются по TITLE из актуального списка источника; имя источника с `:` не помещается в `callback_data`. |
| `test_note_card_has_no_neighbor_navigation_without_siblings` | Для единственной заметки и заметки без SOURCE кнопки перехода не отображаются. |
| `test_edit_field_accepts_any_column_except_id_and_screen` | Меню правки показывает все колонки, кроме ID и SCREEN. |
| `test_edit_prompt_for_source_lists_existing_sources` | Правка SOURCE выводит существующие источники в `<code>` (с экранированием) и не предлагает «-»; для URL — наоборот. |
| `test_edit_prompt_shows_current_value` | Текущее значение ячейки выводится как `Current: <code>...</code>` с экранированием; для пустой ячейки и `-` строка не показывается. |
| `test_edit_cell_saves_or_rejects_value` | Ввод текста: `-` в SOURCE не очищает и просит имя (`EDIT_SOURCE_EMPTY`), новое имя с `:` пишется, `-` в COMMENT по-прежнему очищает. |

### Скриншот и поиск

| Тест | Проверяемое правило |
| --- | --- |
| `test_screenshot_saves_file_id_into_screen` | В SCREEN пишется `photo[-1].file_id` (самый большой размер). |
| `test_screenshot_uses_screen_column_not_comment` | SCREEN ищется по имени, даже с пользовательскими колонками. |
| `test_screenshot_without_photo_sends_warning` | Пустой список фото: предупреждение без записи в таблицу. |
| `test_screenshot_without_screen_column_reports_error` | Нет колонки SCREEN: `ValueError` перехвачен, бот не падает. |
| `test_search_by_title_opens_single_card` | Уникальное совпадение TITLE сразу открывает карточку. |
| `test_search_by_contact_opens_matching_card` | При отсутствии совпадения TITLE контакт ищется по нормализованному номеру, открывается карточка заметки. |
| `test_search_by_title_lists_several_matches` | Несколько совпадений — нумерованный список с источником. |
| `test_search_by_title_nothing_found` | Ничего не найдено — сообщение с экранированным запросом. |
| `test_search_ignores_commands` | Слэш-команды не перехватываются поиском. |
| `test_source_note_number_opens_from_full_list` | Номер заметки из списка «Show all notes» (сохранённый в `source_note_ids`) открывает соответствующую заметку из полного списка. |
| `test_source_note_number_falls_back_to_title_search` | Если списка номеров нет или номер вне диапазона, ввод остаётся поиском по TITLE. |

### Навигация и текст

| Тест | Проверяемое правило |
| --- | --- |
| `test_source_navigation_buttons` | «Sources manage» без Cancel, ввод TITLE — с Cancel. |
| `test_split_messages_respects_limit` | Длинный текст режется на части не длиннее лимита. |
| `test_split_messages_short_text_single_part` | Короткий текст — одна часть, пустой — ни одной. |
| `test_with_min_width` | Распорка добавляется только короткому тексту (по видимому тексту без тегов), через один `\n` и без `\n\n`; повторная не добавляется, длинному — тоже. |
| `test_note_delete_ask_shows_confirmation` | Нажатие «Delete» в карточке открывает экран подтверждения. |
| `test_note_delete_executes_under_user_lock` | Подтверждение удаления удаляет строку заметки под `user_lock`. |
| `test_source_name_with_colon_accepted_in_handlers` | Хендлеры принимают имя источника с `:` и при создании, и при переименовании. |
| `test_parse_note_keeps_colons_in_source` | `Cb.parse_note` для `note_view:<id>:<source>` сохраняет двоеточия в имени (`Resepies: Breakfast`, `Blog: A: B`, `Time 12:30`). |
| `test_plain_text_cleans_tags_and_unescapes_entities` | `plain_text` удаляет HTML-теги и декодирует HTML-сущности. |
| `test_is_quota_error_logic` | `_is_quota_error` определяет ошибку 429 по APIError или тексту. |

---

## `tests/test_notes_wizard.py` — мастер новой заметки

### Выбор источника

| Тест | Проверяемое правило |
| --- | --- |
| `test_add_note_shows_sources_and_new_source_button` | «/add_note» и «➕ Add note» (`start_add_note`) показывают источники и «➕ Новый источник». |
| `test_add_note_without_sources_asks_for_new_source` | Без источников сразу просит имя нового. |
| `test_add_source_lists_existing_sources_and_cancel` | «/add_source» и «➕ Add source» (`start_add_source`): уникальный список источников, Cancel и Main menu. |
| `test_add_source_prompt_formatting` | Промпт нового источника: список уникален, имя экранируется, без источников нет «Existing:». |
| `test_select_source_then_name_creates_note` | Источник → TITLE → заметка создана и отсортирована. |
| `test_wizard_warns_about_duplicate_but_creates_note` | Возможный дубль TITLE в выбранном источнике предупреждается, но создание продолжается. |

### Шаги мастера

| Тест | Проверяемое правило |
| --- | --- |
| `test_wizard_starts_after_title` | Мастер спрашивает DESCRIPTION (первая пользовательская колонка, не ID/SOURCE/TITLE), показывает TITLE и кнопки шага; порядок шагов — DESCRIPTION, URL, SCREEN, STATUS, COMMENT. |
| `test_wizard_full_walkthrough` | Текст → Next (SCREEN, STATUS) → последнее поле COMMENT → открывается карточка. |
| `test_wizard_done_opens_card` | «✅ Done» открывает карточку заметки. |
| `test_wizard_another_note_same_source` | «➕ Add another note» снова просит TITLE того же источника. |
| `test_wizard_buttons_work_after_fsm_reset` | Кнопки мастера работают с пустым FSM (рестарт сервера). |
| `test_wizard_photo_uses_next_then_saves_file_id` | «⏭ Next» доводит до SCREEN, фото пишет file_id в SCREEN и переводит на шаг STATUS (индекс 3), затем COMMENT. |
| `test_wizard_status_prompt_and_keyboard` | На шаге STATUS — кнопки из `buttons.STATUS_*_BUTTON` и отдельная `Empty` (`Cb.wizard_status_empty`, не статус Done). |
| `test_wizard_status_button_writes_and_advances` | `parametrize`: кнопка статуса пишет канонический статус в `STATUS` и переводит к COMMENT. |
| `test_wizard_status_empty_keeps_cell_blank` | «Empty» оставляет `STATUS` пустым (а не `Done`) и продвигает мастер к COMMENT. |
| `test_wizard_status_accepts_text` | Запасной вариант: статус можно ввести текстом, мастер продолжается. |

---

## `tests/test_sources.py` — источники и их заметки

### Список источников

| Тест | Проверяемое правило |
| --- | --- |
| `test_new_source_is_added_as_blank_source` | Источник сохраняется сразу болванкой без ID и TITLE. |
| `test_sources_menu_numbers_and_opens_actions` | «🗂 Sources» нумерует источники и открывает единый экран источника (все заметки номерами в тексте + действия). |
| `test_source_notes_routes_show_same_numbered_screen` | Оба маршрута (`src_show_notes` и legacy `src_notes:<source>`) открывают общий экран с нумерованными заметками и одинаковой клавиатурой действий; `src_notes` проверяется с пустым FSM. |
| `test_empty_source_manage_screen` | Экран источника без заметок: заголовок и действия с подписями. |
| `test_source_actions_show_all_notes` | «📖 Show all notes» выводит полные карточки источника и подсказку `SOURCE_NOTES_NUMBER_HINT`; на клавиатуре только `⬅️ Back` и `🏠 Main menu` (кнопок-номеров нет). |
| `test_source_with_colon_opens_notes_from_buttons` | Источник `Resepies: Breakfast`: номер из «🗂 Sources» открывает его заметки (номера в тексте, `source_note_ids` в FSM, без кнопок-номеров), а `Cb.note_back(note_id)` возвращает в тот же источник без обрезки имени. |
| `test_notes_list_edit_source_button_starts_rename` | «✏️ Edit source» с единого экрана запускает переименование. |
| `test_source_actions_add_note_skips_source_choice` | «➕ Add note» пропускает выбор источника и сразу просит TITLE. |

### Экран источника и «📖 Show all notes» — все заметки целиком

| Тест | Проверяемое правило |
| --- | --- |
| `test_source_screen_shows_all_48_notes` | 48 заметок без обрезки до `PAGE_SIZE`: на экране источника есть «1.» и «48.», внизу `SOURCE_NOTES_NUMBER_HINT`, на клавиатуре только действия и навигация (`Cb.note_view` и `Cb.src_page` отсутствуют), `source_note_ids` хранит все 48 ID, номер «41» из чата открывает нужную заметку. |
| `test_source_screen_shows_all_note_counts` | Граничные количества (1, 40 и 41 заметка) отображаются целиком, подсказка в тексте, кнопок-номеров нет; источник с `:` покрыт отдельным тестом. |
| `test_show_all_notes_has_all_48_without_numbers` | «📖 Show all notes» выводит карточки `1..48` сразу (только `⬅️ Back` и `🏠 Main menu`), подсказка в конце, номер «48» из чата открывает карточку. |
| `test_source_page_callback_redraws_whole_list` | Callback `src_page` от старых сообщений перерисовывает актуальный экран целиком (48 заметок); новые callback-страницы не создаются. |
| `test_source_screen_shows_status_icons` | Значок из `buttons.STATUS_*_ICON` стоит перед названием заметки; у заметок без статуса и с `Empty` значка нет; нумерация сквозная, `source_note_ids` полный. |
| `test_source_screen_status_filter_buttons` | На экране источника ряд фильтра `All` и подписей из `buttons.STATUS_*_BUTTON` (`Cb.src_status_filter`) над действиями источника. |
| `test_source_screen_without_statuses_has_no_filter` | У источника без статусов кнопок фильтра нет. |
| `test_source_status_filter_redraws_screen` | `parametrize` по статусам (`in_progress` и др.): slug из callback переводится в канонический статус, экран перерисовывается (`Status: ...`), остаётся только совпавшая заметка с номером `1` и значком, в `source_note_ids` — один ID, фильтр и подсказка на месте. |
| `test_source_status_filter_all_restores_every_note` | `All` сбрасывает фильтр: снова все заметки, строка `Status:` исчезает, полный `source_note_ids`. |
| `test_show_all_notes_has_status_icons` | «📖 Show all notes»: значки из `buttons.STATUS_*_ICON` после номеров, у заметок без статуса значка нет, на клавиатуре только `⬅️ Back` и `🏠 Main menu`, `source_note_ids` полный. |
| `test_main_menu_button_is_primary_blue` | Кнопка `🏠 Main menu` во всех клавиатурах имеет `style="primary"` (синяя). |

### Восстановление списка источников и индексы

| Тест | Проверяемое правило |
| --- | --- |
| `test_source_screen_same_from_menu_and_note_back` | «🗂 Sources» и «⬅️ Back» из карточки (даже при пустом FSM после рестарта/поиска) открывают один и тот же экран: полный набор кнопок и `source_list` в FSMContext. |
| `test_saved_source_alerts_on_invalid_index` | Индекс вне сохранённого списка (`[]`, `["Blog"]`, `["Blog", "News"]`) — alert SOURCE_LOST без падения. |
| `test_source_delete_count_is_fresh_after_opening_source_screen` | Подтверждение удаления после открытия экрана источника использует актуальное число заметок. |

### Переименование и удаление

| Тест | Проверяемое правило |
| --- | --- |
| `test_sources_menu_rename_flow` | Rename → новое имя → отчёт и список заметок (2 сообщения). |
| `test_sources_menu_delete_flow` | Delete → подтверждение → Yes, delete → список источников. |

---

## `tests/test_columns.py` — экран «📋 Columns»

| Тест | Проверяемое правило |
| --- | --- |
| `test_columns_menu_lists_only_custom_columns` | В списке только пользовательские колонки, индексы — в FSM. |
| `test_column_number_opens_actions` | Номер открывает меню действий колонки с короткими подписями. |
| `test_change_order_full_flow` | Изменение порядка «2 1 3» переставляет средние колонки. |
| `test_order_cancel_returns_to_columns` | Cancel возвращает к списку колонок без изменений. |
| `test_bad_order_keeps_user_in_order_state` | Неверный ввод — подсказка и ожидание повтора. |
| `test_screen_column_cannot_be_deleted` | У SCREEN есть переименование, но нет удаления. |
| `test_columns_menu_add_column_prompt` | «➕ Add column» спрашивает имя колонки. |
| `test_new_column_gets_into_numbered_list` | Новая колонка появляется в нумерованном списке. |
| `test_cancel_input_in_add_and_rename_states` | «✖️ Cancel» работает на шагах добавления и переименования колонки. |
| `test_column_states_wrong_type_message` | Не-текстовое сообщение в состояниях `ColumnStates` возвращает подсказку. |
| `test_delete_protected_column_alert_plain_text` | Alert при удалении защищённой колонки выводится чистым текстом без `&amp;`. |
| `test_rows_per_row_validation` | `keyboards._rows` выбрасывает `ValueError` при `per_row < 1`. |


---

## `tests/test_ai_note.py` — ✨ AI Note (черновик из скриншота/ссылки/текста)

Клиент модели подменяется двойником (`ai_client` в самом файле), сеть не нужна.
`ai_client()` собирается подменой `openai.OpenAI`: парсер синхронный, поэтому
async-клиент не годится. Сценарии собираются хелпером `_setup_ai`
(ключ + репозиторий на `FakeSheet` + открытый экран ✨ AI Note), а строки листа
ищутся через `_row_with_title` по `TITLE`, а не по позиции после сортировки.
Каскад проверяется на `AiNoteParser(client, "test-model", providers=[...])`
(хелперы `_stub` — клиент резерва — и `_providers` — ступени OpenRouter/Cohere).

### Разбор ответа модели

| Тест | Проверяемое правило |
| --- | --- |
| `test_extract_json_round_trip` | Строгий JSON читается и в обёртке ```` ```json ````, и с текстом вокруг объекта (сравнение целиком), а текст без объекта, пустая строка и JSON-массив — `AiDraftError` (один параметризованный тест). |
| `test_vision_error_is_reported_only_for_photo` | Жалоба модели на картинку — `AiVisionError` только когда прислано фото; без фото проверяется исходный `RuntimeError` провайдера с сообщением об ошибке. |
| `test_link_without_json_falls_back_to_base_draft` | Закрытая ссылка (`lnkd.in`) и ответ без JSON: возвращается черновик ссылки (`title` = URL), `URL` заполняется при наличии колонки, `file_id` фото не теряется. |
| `test_link_page_content_is_included_in_model_prompt` | URL всегда передаётся модели; заголовок и текст страницы добавляются, когда страница доступна, и не добавляются при пустом результате загрузки. |
| `test_parse_keeps_only_known_columns_and_file_id` | `fields` фильтруются строго по шапке листа, `file_id` фото уходит в черновик (SCREEN). |
| `test_parse_accepts_legacy_reply_shapes` | Старые ответы модели (`extra_fields` и плоские ключи) по-прежнему разбираются. |
| `test_parse_sends_photo_as_image_url` | Фото передаётся как `image_url` (`data:image/jpeg;base64,...`). |
| `test_system_prompt_contains_columns_schema` | Схема `fields` в промпте строится из колонок листа, плюс правила `AI_PROMT`, источники и инструкция писать на русском (бренды/ссылки/цифры не переводятся). |
| `test_field_headers_follow_current_table_columns` | `field_headers`: только заполняемые колонки, скриншот исключается по позиции, служебная `STATUS` — тоже. |
| `test_draft_fields_skip_service_columns` | `draft_fields`: все заполненные поля черновика + SCREEN, без служебных колонок. |

### SSRF-защита ссылок (`fetch_page`)

| Тест | Проверяемое правило |
| --- | --- |
| `test_fetch_page_blocks_unsafe_urls` | `_is_safe_public_url` и `fetch_page` отвергают loopback, localhost, link-local, private, multicast, reserved, `file://`, `ftp://` и URL без host; сетевой запрос при этом не отправляется. |
| `test_is_safe_public_url_fails_on_dns_error` | `socket.gaierror` при резолве — адрес считается небезопасным (`False`). |
| `test_fetch_page_blocks_redirect_to_private_ip` | Редирект на `169.254.169.254` блокируется: запрос идёт с `allow_redirects=False`, второго запроса нет. |
| `test_fetch_page_pins_checked_ip_and_preserves_host_and_tls` | Проверенный IP доходит до сокетного слоя, исходное имя сохраняется в `Host`, SNI и проверке TLS-сертификата; приватный вызов пула изолирован в подменённом сетевом запросе. |
| `test_fetch_page_does_not_reresolve_after_dns_rebinding` | Host разрешается один раз; последующая подмена DNS на loopback не меняет закреплённый адрес соединения. |
| `test_fetch_page_rejects_mixed_public_and_private_dns_answers` | Hostname полностью блокируется, если среди DNS-ответов есть хотя бы один приватный адрес. |

### Бюджет каскада (`CASCADE_TIMEOUT`)

| Тест | Проверяемое правило |
| --- | --- |
| `test_parse_stops_on_exhausted_cascade_budget` | При исчерпании `CASCADE_TIMEOUT` оставшиеся модели не пробуются, а `timeout` запроса урезан до `min(MODEL_TIMEOUT, remaining)`. |
| `test_parse_passes_model_timeout_by_default` | При свежем бюджете запрос ограничен `MODEL_TIMEOUT`. |

### Каскад провайдеров

| Тест | Проверяемое правило |
| --- | --- |
| `test_ai_service_chain_builds_providers` | Сборка каскада по наличным ключам (`parametrize`): все три ➔ `Google ➔ OpenRouter ➔ Cohere`, только Google ➔ только Google, без ключей ➔ `RuntimeError` (`has_ai_key`). Проверяет дефолтные base_url/модели, клиенты `OpenAI(max_retries=0)`, у Google без `AI_MODEL` — встроенный список и Vision-модели. |
| `test_text_cascade_moves_to_next_provider` | Текст (`parametrize`): отказ ступени (`RuntimeError` со статусом) — Google ➔ OpenRouter, Google+OpenRouter ➔ Cohere; `model_name` = `OpenRouter/openrouter/free` или `Cohere/<первая command-модель>`. |
| `test_ai_cascade_logs_step_timing_and_final_model` | Для ступени каскада в логе есть `elapsed_ms`, исход шага и итоговая пара provider/model. |
| `test_invalid_json_tries_next_model_within_provider` | Невалидный JSON для текста — без падения: явные `fallbacks = ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite")`, `calls` проходит по `["first-model", *fallbacks]`. |
| `test_split_models_merges_primary_and_fallbacks` | `split_models`: основная модель + запасные (без потерь), список через `,`/`;`/пробелы, без дублей, только fallback и пусто. |

| `test_google_vision_models_receive_photo` | Модель без vision отвергла фото — следующая Vision-модель Google читает его, `model_name` — она. |

### Правила из таблицы и настройки

| Тест | Проверяемое правило |
| --- | --- |
| `test_get_ai_prompt_reads_service_row` | `get_ai_prompt`: строка `AI_PROMT` по TITLE/SOURCE, текст из DESCRIPTION (иначе — пусто). |
| `test_without_key_main_menu_still_works` | «✨ AI Note» есть в главном меню; без ключей бот работает (`has_ai_key()` — False). |
| `test_ai_client_returns_sync_client` | `ai_client()` берёт синхронный `openai.OpenAI` (не `AsyncOpenAI`) и передаёт ключ, `AI_BASE_URL`, `max_retries=0` и таймаут: `parse` не получает корутину, а повторы делает каскад. |

### Сценарий

| Тест | Проверяемое правило |
| --- | --- |

| `test_ai_note_entry_points_share_scenario` | Smoke: «/ai_note» и «✨ AI Note» приводят к одному хендлеру `start_ai_note` — экран `AI_NOTE_PROMPT` и состояние `wait_message`.
| `test_ai_note_entry_points_explain_missing_key` | Без единого ключа (даже если задан резервный) обе точки входа отвечают `AI_NO_KEY` и не входят в состояние ожидания. |
| `test_ai_note_draft_from_text_then_save` | Текст → статус анализа → «✨ AI Draft» с кнопками → «✅ Save» пишет поля и открывает карточку; строка ищется по `TITLE`. |
| `test_ai_note_warns_about_duplicate_but_saves` | Совпавший после нормализации TITLE вызывает мягкое предупреждение, но заметка всё равно сохраняется. |
| `test_ai_note_follows_renamed_and_new_columns` | `DESCRIPTION` ➔ `SUMMARY` и новая `SALARY`: попадают в системный промпт, предпросмотр и соответствующие колонки листа. |
| `test_ai_note_photo_saves_file_id_into_screen` | Фото разбирается, при сохранении `file_id` самого большого размера попадает в SCREEN. |
| `test_ai_note_link_uses_page_title` | Ссылка: страница загружается через `fetch_page` и попадает в разбор. |
| `test_ai_note_change_source_updates_draft` | «🗂 Change source»: выбор из списка меняет SOURCE черновика. |
| `test_ai_note_new_source_from_draft` | «➕ New source» в черновике добавляет источник и ставит его в SOURCE. |
| `test_ai_note_edit_title_before_save` | «✏️ Edit title»: свой заголовок виден в предпросмотре и попадает в таблицу. |
| `test_ai_note_broken_model_answer_is_reported` | Модель ответила без JSON — пользователь видит AI_FAILED, лист не тронут. |
| `test_ai_note_photo_on_text_model_hints_vision` | Фото и все модели без vision — подсказка указать Vision-модель в `AI_MODEL`, лист не тронут. |
| `test_ai_note_draft_shows_model_caption` | В предпросмотре черновика есть `🤖 <i>Model: Google AI Studio/test-model</i>` после полей. |
| `test_ai_note_link_draft_without_model_hides_caption` | Ссылка-заглушка (никто не вернул JSON) — подписи модели в предпросмотре нет. |

---

## `tests/test_bot.py` — сборка приложения, команды, меню и синхронизация

| Тест | Проверяемое правило |
| --- | --- |
| `test_register_routers_wiring` | `register_routers()` вызывается без ошибок: каждый роутер подключён ровно один раз (в т.ч. `ai_router` не дублируется внутри `notes_handler.router`), `ai_router` стоит перед роутером заметок (AiStates — раньше поиска), а повторный вызов бросает `RuntimeError` и не раздувает список подроутеров. |
| `test_main_menu_has_sync_button` | В главном меню есть «🔄 Sync» с `Cb.SYNC`, рядом с «📊 Columns». |
| `test_help_text_sections` | `/help` разбит на три раздела (создание/просмотр/таблица) и упоминает `✨ AI Note`, `🗂 Sources`, `📊 Columns`, `🔄 Sync`, `/refresh`, `/table`. |
| `test_cmd_help_answers_html_with_back_button` | «/help» сбрасывает сценарий и отвечает `buttons.HELP_TEXT` одной кнопкой «🏠 Main menu» (`Cb.TO_MAIN`). |
| `test_command_reports_answer_error` | «/help» и «/table» (общий хелпер `_start_session`) — один параметризованный тест: сбой отправки уходит в `send_error_message`, а не остаётся только в логе aiogram. |
| `test_cmd_start_registers_sheets_and_opens_menu` | `/start` вызывает `setup_user_sheets` с `from_user` события, сбрасывает FSM и открывает главное меню. |
| `test_cmd_start_reports_setup_error` | Сбой регистрации вкладок показывается через `send_error_message`; главное меню при этом не отправляется. |
| `test_cmd_start_ignores_event_without_user` | Сообщение без `from_user` не регистрирует вкладки и не отправляет ничего. |
| `test_cmd_table_shows_link_for_admin` | Админ получает `buttons.TABLE_LINK_PROMPT` с кнопкой-ссылкой на таблицу (`URL`), состояние сброшено. |
| `test_cmd_table_denies_regular_user` | Не-админу уходит только `buttons.ADMIN_ONLY`, ссылка на таблицу не показывается. |
| `test_cmd_table_ignores_event_without_user` | Без `from_user` «/table» молча завершается: ни отказа, ни ссылки (через публичный `bot.cmd_table`). |
| `test_back_to_main_clears_state_and_opens_menu` | «🏠 Main menu»: кнопка погашена, FSM сброшен, главное меню открыто. |
| `test_cmd_refresh_clears_cache_and_rereads` | `/refresh` (общий `sync_notes`) инвалидирует кэш по `user_id` события (`calls == [99]`), физически сортирует лист (`sort_notes`), перечитывает его (ручная строка с пробелами встала по `(SOURCE, TITLE)`) и отправляет одно сообщение `buttons.SYNCED`. |
| `test_cb_sync_invalidates_cache_and_refreshes_notes` | «🔄 Sync» идёт через тот же `sync_notes`: кэш сброшен, лист отсортирован, свежая заметка читается, отправлено ровно одно сообщение — `buttons.SYNCED`. |
| `test_sync_reports_read_error` | Параметризованный тест для `/refresh` и «🔄 Sync»: ошибка чтения после сброса кэша показывается пользователю, главное меню всё равно открывается. |
| `test_serve_health_logs_start_failure` | Падение `run_health_server` в фоновом потоке попадает в лог (`logger.exception`), а не исчезает молча. |
| `test_start_health_server_runs_target_in_thread` | `_start_health_server` запускает именно `_serve_health` в daemon-потоке. |
| `test_setup_bot_fails_without_token` | Невалидный `BOT_TOKEN` останавливает запуск до старта polling (`RuntimeError` пробрасывается). |
| `test_main_wires_startup_steps` | `main` настраивает логирование и выполняет шаги `health` ➔ `setup` ➔ `polling` именно в этом порядке. |
