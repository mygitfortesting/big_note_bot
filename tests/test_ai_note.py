"""✨ AI Note: разбор текста/ссылки/фото, предпросмотр черновика и сохранение."""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from types import SimpleNamespace
from typing import Any

import openai
import pytest

from config import (
    DEFAULT_AI_BASE_URL,
    DEFAULT_AI_MODEL,
    NOTES_HEADERS,
    ai_api_key,
    ai_base_url,
    ai_model,
    backup2_ai_api_key,
    backup2_ai_base_url,
    backup2_ai_model,
    backup_ai_api_key,
    backup_ai_base_url,
    backup_ai_model,
    has_ai_key,
)
from handlers import ai_note_handler
from services import ai_parser, buttons, keyboards

# Приватный хелпер: тесты SSRF проверяют именно его решение.
from services.ai_parser import (  # noqa: PLC2701
    AI_PROMPT_HEADER,
    DEFAULT_BACKUP2_BASE_URL,
    DEFAULT_BACKUP2_MODELS,
    DEFAULT_BACKUP_BASE_URL,
    DEFAULT_BACKUP_MODEL,
    DEFAULT_FALLBACK_MODELS,
    DEFAULT_VISION_MODELS,
    PROVIDER_COHERE,
    PROVIDER_GOOGLE,
    PROVIDER_OPENROUTER,
    AiDraftError,
    AiNoteDraft,
    AiNoteParser,
    AiProvider,
    _is_safe_public_url,  # тесты SSRF проверяют его решение
)
from services.callback import Cb
from services.sheets import NoteRepository
from tests.conftest import UseRepo, callback, flat, message
from tests.factories import note_row, repo_for, rows_by_header
from tests.fakes import FakeSheet, FakeState

#: Фикстура ``ai_client`` — двойник клиента модели с журналом запросов.
UseAi = dict[str, Any]

#: Ответ модели в «человеческой» обёртке ```json ... ```.
AI_REPLY = (
    "```json\n"
    '{"source": "Blog", "title": "AI title", '
    '"fields": {"DESCRIPTION": "AI text", "PRICE": "10$", '
    '"UNKNOWN": "x"}}\n'
    "```"
)


@pytest.fixture()
def ai_client() -> dict[str, Any]:
    """Двойник клиента модели: журнал запросов и подменяемый ответ."""
    state: dict[str, Any] = {"calls": [], "reply": AI_REPLY}

    def create(**kwargs: Any) -> Any:
        state["calls"].append(kwargs)
        if state.get("error"):
            raise RuntimeError(state["error"])
        reply = SimpleNamespace(content=state["reply"])
        return SimpleNamespace(choices=[SimpleNamespace(message=reply)])

    completions = SimpleNamespace(create=create)
    state["chat"] = SimpleNamespace(completions=completions)
    return state


class _Photo:
    """Один размер фото: Telegram отдаёт список, бот берёт последний."""

    def __init__(self, file_id: str) -> None:
        self.file_id = file_id


def _client(ai_client: UseAi) -> Any:
    """Клиент для ``AiNoteParser``: он обращается к ``client.chat.completions``."""
    return SimpleNamespace(chat=ai_client["chat"])


def _stub(
    reply: str = AI_REPLY, error: str | None = None
) -> tuple[UseAi, list[dict[str, Any]]]:
    """Клиент резерва: записывает запросы, отвечает ``reply`` или бросает ошибку."""
    calls: list[dict[str, Any]] = []

    def create(**kwargs: Any) -> Any:
        calls.append(kwargs)
        if error:
            raise RuntimeError(error)
        message = SimpleNamespace(content=reply)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])

    state: UseAi = {"chat": SimpleNamespace(completions=SimpleNamespace(create=create))}
    return state, calls


def _providers(
    openrouter: UseAi | None = None, cohere: UseAi | None = None
) -> list[AiProvider]:
    """Резервы каскада после Google AI Studio (None — ступень без ключа)."""
    providers: list[AiProvider] = []
    if openrouter is not None:
        providers.append(
            AiProvider(
                name=PROVIDER_OPENROUTER,
                client=_client(openrouter),
                models=(DEFAULT_BACKUP_MODEL,),
            )
        )
    if cohere is not None:
        providers.append(
            AiProvider(
                name=PROVIDER_COHERE,
                client=_client(cohere),
                models=DEFAULT_BACKUP2_MODELS,
            )
        )
    return providers


def _use_ai_key(monkeypatch: pytest.MonkeyPatch, ai_client: UseAi) -> None:
    """Ключ модели для хендлера: настоящий клиент провайдера не создаётся."""
    monkeypatch.setattr(ai_note_handler, "has_ai_key", lambda: True)
    monkeypatch.setattr(
        ai_note_handler,
        "ai_service",
        lambda: AiNoteParser(_client(ai_client), "test-model"),
    )


def _open_ai(state: FakeState) -> None:
    """Открывает экран ✨ AI Note у уже подменённого репозитория."""
    asyncio.run(ai_note_handler.start_ai_note(callback(Cb.AI_NOTE), state))


def _setup_ai(
    monkeypatch: pytest.MonkeyPatch,
    ai_client: UseAi,
    use_repo: UseRepo,
    headers: list[str] | None = None,
    rows: list[list[str]] | None = None,
) -> tuple[NoteRepository, FakeSheet, FakeState]:
    """Ключ + репозиторий на FakeSheet + открытый экран ✨ AI Note.

    Один шаг для всех сценариев: подмена AI-ключа, подмена ``repo_of``
    тестовым листом (``rows`` — свои строки, по умолчанию одна «Blog»)
    и вход в сценарий (FSM в состоянии ожидания сообщения).
    """
    _use_ai_key(monkeypatch, ai_client)
    data = [note_row("1", "Blog", "a")] if rows is None else rows
    repo, sheet = repo_for(data, headers=headers)
    use_repo(repo)
    state = FakeState()
    _open_ai(state)
    return repo, sheet, state


def _row_with_title(sheet: FakeSheet, title: str) -> dict[str, str]:
    """Строка листа по её TITLE — не зависит от алфавитной сортировки."""
    return next(row for row in rows_by_header(sheet) if row["TITLE"] == title)


def _draft(state: FakeState, text: str = "Forwarded text") -> Any:
    """Сообщение с текстом ➔ черновик; возвращает само сообщение с ответами."""
    draft_message = message(text, user_id=1)
    asyncio.run(ai_note_handler.got_ai_message(draft_message, state))
    return draft_message


def test_without_key_main_menu_still_works(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Главное меню содержит ✨ AI Note, пустые ключи его не ломают."""
    for name in (
        "AI_API_KEY",
        "BACKUP_AI_API_KEY",
        "BACKUP2_AI_API_KEY",
    ):
        monkeypatch.delenv(name, raising=False)

    texts = [button.text for button in flat(keyboards.main_menu())]

    assert buttons.AI_NOTE in texts
    assert not has_ai_key()


# --- Сервис разбора ---


def test_ai_client_returns_sync_client(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    ai_client() берёт синхронный ``OpenAI``, а не ``AsyncOpenAI``.

    ``AiNoteParser.parse`` читает ``response.choices`` сразу после вызова
    (он и так идёт в потоке): async-клиент вернул бы корутину —
    ``AttributeError: 'coroutine' object has no attribute 'choices'``.
    """
    created: dict[str, Any] = {}

    class _SyncClient:
        """Подмена openai.OpenAI: запоминает аргументы конструктора."""

        def __init__(self, **kwargs: Any) -> None:
            created.update(kwargs)

    monkeypatch.setattr(openai, "OpenAI", _SyncClient)
    monkeypatch.setattr(ai_note_handler, "ai_api_key", lambda: "test-key")
    monkeypatch.setattr(ai_note_handler, "ai_base_url", lambda: "https://ai")

    client = ai_note_handler.ai_client()

    assert isinstance(client, _SyncClient)
    assert created["api_key"] == "test-key"
    assert created["base_url"] == "https://ai"
    # Повторы внутри SDK съели бы время: каскад сам переходит к след. модели.
    assert created["max_retries"] == 0
    assert created["timeout"] == ai_parser.MODEL_TIMEOUT


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        pytest.param(
            '{"source": "Blog", "title": "T"}',
            {"source": "Blog", "title": "T"},
            id="plain",
        ),
        pytest.param('```json\n{"title": "T"}\n```', {"title": "T"}, id="fenced"),
        pytest.param(
            'Here you go:\n{"title": "T"}\nDone',
            {"title": "T"},
            id="prose-around",
        ),
        pytest.param("No JSON here", None, id="prose-raw"),
        pytest.param("", None, id="empty"),
        pytest.param("[1, 2]", None, id="json-array"),
    ],
)
def test_extract_json_round_trip(raw: str, expected: dict[str, Any] | None) -> None:
    """Валидный JSON читается в любой обёртке, мусор — AiDraftError."""
    if expected is None:
        with pytest.raises(AiDraftError):
            ai_parser.extract_json(raw)
        return
    assert ai_parser.extract_json(raw) == expected


@pytest.mark.parametrize(
    "needs_vision",
    [
        pytest.param(True, id="image-rejected"),
        pytest.param(False, id="plain-error"),
    ],
)
def test_vision_error_is_reported_only_for_photo(
    ai_client: UseAi, needs_vision: bool
) -> None:
    """Жалоба модели на картинку -> AiVisionError, но только когда прислали фото."""
    ai_client["error"] = "400: This model does not support image_url input"
    image = b"\xff\xd8jpeg" if needs_vision else None

    if needs_vision:
        with pytest.raises(ai_parser.AiVisionError):
            AiNoteParser(_client(ai_client), "test-model").parse("", image=image)
    else:
        with pytest.raises(
            RuntimeError, match="400: This model does not support image_url input"
        ):
            AiNoteParser(_client(ai_client), "test-model").parse("", image=image)


@pytest.mark.parametrize(
    ("page_title", "page_body"),
    [
        pytest.param("Page title", "Page body", id="page-fetched"),
        pytest.param("", "", id="page-unavailable"),
    ],
)
def test_link_page_content_is_included_in_model_prompt(
    monkeypatch: pytest.MonkeyPatch,
    ai_client: UseAi,
    page_title: str,
    page_body: str,
) -> None:
    """В модель уходят URL и доступное содержимое страницы, если оно есть."""
    monkeypatch.setattr(ai_parser, "fetch_page", lambda url: (page_title, page_body))

    draft = AiNoteParser(_client(ai_client), "test-model").parse(
        "https://example.com", sources=["Blog"], columns=["PRICE"]
    )

    user_text = ai_client["calls"][-1]["messages"][1]["content"][0]["text"]

    assert user_text.startswith("URL: https://example.com")
    assert ("Page title" in user_text) is bool(page_title)
    assert ("Page body" in user_text) is bool(page_body)
    assert draft.title == "AI title"


@pytest.mark.parametrize(
    ("columns", "file_id", "expected_fields"),
    [
        pytest.param(
            ["URL", "PRICE"],
            "",
            {"URL": "https://lnkd.in/eAbCdEf"},
            id="url-column",
        ),
        pytest.param(["PRICE"], "photo-1", {}, id="no-url-column-photo"),
    ],
)
def test_link_without_json_falls_back_to_base_draft(
    monkeypatch: pytest.MonkeyPatch,
    ai_client: UseAi,
    columns: list[str],
    file_id: str,
    expected_fields: dict[str, str],
) -> None:
    """Ответ модели без JSON на закрытую ссылку: черновик ссылки, не ошибка."""
    monkeypatch.setattr(ai_parser, "fetch_page", lambda url: ("", ""))
    ai_client["reply"] = "Sorry, I cannot open this link."

    draft = AiNoteParser(_client(ai_client), "test-model").parse(
        "https://lnkd.in/eAbCdEf", file_id=file_id, columns=columns
    )

    assert draft.title == "https://lnkd.in/eAbCdEf"
    assert draft.fields == expected_fields and draft.screen == file_id


def test_text_without_json_still_raises_with_preview(ai_client: UseAi) -> None:
    """Обычный текст без JSON — AiDraftError с началом ответа модели."""
    ai_client["reply"] = "Sorry, no JSON here at all"

    with pytest.raises(ai_parser.AiDraftError) as error:
        AiNoteParser(_client(ai_client), "test-model").parse("Forwarded text")

    assert "AI returned no JSON object" in str(error.value)
    assert "Sorry, no JSON here at all" in str(error.value)


def test_parse_keeps_only_known_columns_and_file_id(ai_client: UseAi) -> None:
    """fields фильтруются по шапке, file_id фото уходит в SCREEN."""
    draft = AiNoteParser(_client(ai_client), "test-model").parse(
        "Forwarded text", file_id="photo-1", sources=["Blog"], columns=["PRICE"]
    )

    # UNKNOWN из ответа модели в черновик не попадает: такой колонки нет.
    assert draft.fields == {"PRICE": "10$"} and draft.screen == "photo-1"


# --- Каскад провайдеров: Google AI Studio ➔ OpenRouter ➔ Cohere ---


@pytest.mark.parametrize(
    ("keys", "expected"),
    [
        pytest.param(
            {
                "AI_API_KEY": "google-key",
                "BACKUP_AI_API_KEY": "openrouter-key",
                "BACKUP2_AI_API_KEY": "cohere-key",
            },
            [PROVIDER_GOOGLE, PROVIDER_OPENROUTER, PROVIDER_COHERE],
            id="three-keys",
        ),
        pytest.param(
            {"AI_API_KEY": "google-key"},
            [PROVIDER_GOOGLE],
            id="google-only",
        ),
        pytest.param({}, [], id="without-keys"),
    ],
)
def test_ai_service_chain_builds_providers(
    monkeypatch: pytest.MonkeyPatch,
    keys: dict[str, str],
    expected: list[str],
) -> None:
    """Сборка каскада по наличным ключам: все три ➔ только Google ➔ RuntimeError.

    Ступень без ключа пропускается; без единого ключа `ai_service()` падает
    с `RuntimeError` про `AI_API_KEY`. Клиенты — синхронные `OpenAI`
    с `max_retries=0` и своим `base_url`; модели Google по умолчанию —
    встроенный список, у резервов — свои модели.
    """
    clients: list[dict[str, Any]] = []

    class _SyncClient:
        """Подмена openai.OpenAI (сеть не трогаем), запоминает аргументы."""

        def __init__(self, **kwargs: Any) -> None:
            clients.append(kwargs)

    monkeypatch.setattr(openai, "OpenAI", _SyncClient)
    for name in ("AI_API_KEY", "BACKUP_AI_API_KEY", "BACKUP2_AI_API_KEY"):
        if name in keys:
            monkeypatch.setenv(name, keys[name])
        else:
            monkeypatch.delenv(name, raising=False)
    # Основная ступень — Google AI Studio; пустая модель = встроенный каскад.
    monkeypatch.delenv("AI_MODEL", raising=False)

    assert ai_api_key() == keys.get("AI_API_KEY", "")
    assert ai_base_url() == DEFAULT_AI_BASE_URL
    assert DEFAULT_AI_BASE_URL == (
        "https://generativelanguage.googleapis.com/v1beta/openai/"
    )
    assert ai_model() == DEFAULT_AI_MODEL == ""
    assert backup_ai_api_key() == keys.get("BACKUP_AI_API_KEY", "")
    assert backup2_ai_api_key() == keys.get("BACKUP2_AI_API_KEY", "")
    assert backup_ai_base_url() == DEFAULT_BACKUP_BASE_URL
    assert backup_ai_model() == DEFAULT_BACKUP_MODEL == "openrouter/free"
    assert backup2_ai_base_url() == DEFAULT_BACKUP2_BASE_URL
    assert backup2_ai_model() == ",".join(DEFAULT_BACKUP2_MODELS)

    if not expected:
        assert not has_ai_key()
        with pytest.raises(RuntimeError, match="AI_API_KEY"):
            ai_note_handler.ai_service()
        return

    assert has_ai_key()
    providers = ai_note_handler.ai_service().providers()

    assert [provider.name for provider in providers] == expected
    assert [args["base_url"] for args in clients] == [
        DEFAULT_AI_BASE_URL,
        DEFAULT_BACKUP_BASE_URL,
        DEFAULT_BACKUP2_BASE_URL,
    ][: len(expected)]
    assert all(args["max_retries"] == 0 for args in clients)
    google = providers[0]
    assert google.models[: len(DEFAULT_FALLBACK_MODELS)] == DEFAULT_FALLBACK_MODELS
    assert google.vision_models == DEFAULT_VISION_MODELS
    if PROVIDER_OPENROUTER in expected:
        assert providers[1].models == (DEFAULT_BACKUP_MODEL,)
    if PROVIDER_COHERE in expected:
        assert providers[-1].models == DEFAULT_BACKUP2_MODELS


@pytest.mark.parametrize(
    ("mode", "expected_model"),
    [
        pytest.param(
            "openrouter",
            f"{PROVIDER_OPENROUTER}/{DEFAULT_BACKUP_MODEL}",
            id="google-then-openrouter",
        ),
        pytest.param(
            "cohere",
            f"{PROVIDER_COHERE}/{DEFAULT_BACKUP2_MODELS[0]}",
            id="google-openrouter-then-cohere",
        ),
    ],
)
def test_text_cascade_moves_to_next_provider(
    ai_client: UseAi, mode: str, expected_model: str
) -> None:
    """Отказ ступени (RuntimeError со статусом) ➔ разбор на следующей ступени.

    `model_name` черновика показывает сработавшую пару.
    """
    ai_client["error"] = "404: model not found"
    if mode == "openrouter":
        openrouter, openrouter_calls = _stub()
        providers = _providers(openrouter)
    else:
        openrouter, openrouter_calls = _stub(error="429: rate limit")
        cohere, cohere_calls = _stub()
        providers = _providers(openrouter, cohere)

    draft = AiNoteParser(
        _client(ai_client),
        "test-model",
        fallback_models=(),
        providers=providers,
    ).parse("Forwarded text")

    assert draft.title == "AI title"
    assert draft.model_name == expected_model
    if mode == "openrouter":
        assert openrouter_calls[0]["model"] == DEFAULT_BACKUP_MODEL
    else:
        assert openrouter_calls
        assert cohere_calls[0]["model"] == DEFAULT_BACKUP2_MODELS[0]


def test_ai_cascade_logs_step_timing_and_final_model(
    ai_client: UseAi, caplog: Any
) -> None:
    """Логи каскада содержат длительность шага, исход и итоговую модель."""
    with caplog.at_level("INFO", logger="services.ai_parser"):
        draft = AiNoteParser(
            _client(ai_client), "test-model", fallback_models=()
        ).parse("Forwarded text")

    assert draft.model_name == f"{PROVIDER_GOOGLE}/test-model"
    assert "elapsed_ms=" in caplog.text
    assert "outcome=success" in caplog.text
    assert f"final_step={PROVIDER_GOOGLE}/test-model" in caplog.text


def test_invalid_json_tries_next_model_within_provider(ai_client: UseAi) -> None:
    """Невалидный JSON для текста — сразу следующая модель Google, а не ошибка."""
    fallbacks = ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite")
    ai_client["reply"] = "Sorry, no JSON"
    calls = ai_client["calls"]

    with pytest.raises(ai_parser.AiDraftError):
        AiNoteParser(
            _client(ai_client),
            "first-model",
            fallback_models=fallbacks,
        ).parse("Forwarded text")

    # ``split_models`` не теряет ни основную модель, ни запасные.
    assert [call["model"] for call in calls] == ["first-model", *fallbacks]


@pytest.mark.parametrize(
    ("value", "fallback", "expected"),
    [
        pytest.param(
            "m1",
            ("m2", "m3"),
            ("m1", "m2", "m3"),
            id="primary-plus-fallback",
        ),
        pytest.param("a, b;c", (), ("a", "b", "c"), id="env-list"),
        pytest.param("a,b", ("b", "c"), ("a", "b", "c"), id="no-duplicates"),
        pytest.param("", ("m2",), ("m2",), id="fallback-only"),
        pytest.param("", (), (), id="empty"),
    ],
)
def test_split_models_merges_primary_and_fallbacks(
    value: str, fallback: tuple[str, ...], expected: tuple[str, ...]
) -> None:
    """split_models: настроенные модели + запасные, без потерь и дублей."""
    assert ai_parser.split_models(value, fallback) == expected


def test_google_vision_models_receive_photo(ai_client: UseAi) -> None:
    """Модель без vision отвергла фото — Vision-модель Google спасает разбор."""
    calls = ai_client["calls"]

    def create(**kwargs: Any) -> Any:
        calls.append(kwargs)
        if kwargs["model"] != DEFAULT_VISION_MODELS[0]:
            raise RuntimeError("400: This model does not support image_url input")
        message = SimpleNamespace(content=AI_REPLY)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])

    completions = SimpleNamespace(create=create)
    client = SimpleNamespace(chat=SimpleNamespace(completions=completions))

    draft = AiNoteParser(client, "test-model", fallback_models=()).parse(
        "", image=b"\xff\xd8jpeg", file_id="big"
    )

    assert draft.model_name == f"{PROVIDER_GOOGLE}/{DEFAULT_VISION_MODELS[0]}"
    assert [call["model"] for call in calls] == ["test-model", DEFAULT_VISION_MODELS[0]]
    assert draft.screen == "big"


@pytest.mark.parametrize(
    "reply",
    [
        pytest.param(
            '{"source": "Blog", "title": "T", "extra_fields": {"PRICE": "10$"}}',
            id="legacy-extra-fields",
        ),
        pytest.param(
            '{"source": "Blog", "title": "T", "PRICE": "10$"}',
            id="flat-keys",
        ),
    ],
)
def test_parse_accepts_legacy_reply_shapes(ai_client: UseAi, reply: str) -> None:
    """Старые форматы ответа (extra_fields / плоские ключи) по-прежнему читаются."""
    ai_client["reply"] = reply

    draft = AiNoteParser(_client(ai_client), "test-model").parse(
        "Forwarded text", sources=["Blog"], columns=["PRICE"]
    )

    assert draft.fields == {"PRICE": "10$"}


def test_parse_sends_photo_as_image_url(ai_client: UseAi) -> None:
    """Фото уходит в модель как ``image_url`` data-URL, а не текстом."""
    AiNoteParser(_client(ai_client), "test-model").parse(
        "", image=b"\xff\xd8jpeg", file_id="big"
    )

    image = ai_client["calls"][-1]["messages"][1]["content"][-1]

    assert image["type"] == "image_url"
    assert image["image_url"]["url"].startswith("data:image/jpeg;base64,")


def test_system_prompt_contains_columns_schema(ai_client: UseAi) -> None:
    """Промпт: правила из таблицы, источники и схема ответа по колонкам листа."""
    columns = ["SUMMARY", "URL", "SALARY"]
    AiNoteParser(_client(ai_client), "test-model").parse(
        "text", sources=["Blog"], columns=columns, ai_prompt="Always use $"
    )

    system = ai_client["calls"][-1]["messages"][0]["content"]
    schema = '{"SUMMARY": "...", "URL": "...", "SALARY": "..."}'

    assert AI_PROMPT_HEADER in system and schema in system
    assert all(part in system for part in ("Always use $", "Blog", "SALARY"))
    # Язык по умолчанию — русский; правила таблицы могут его переопределить.
    assert "Russian" in system and "brand or technology names" in system
    assert "extra_fields" not in system


def test_field_headers_follow_current_table_columns() -> None:
    """field_headers: только заполняемые колонки, скриншот — по позиции."""
    headers = ["ID", "SOURCE", "TITLE", "SUMMARY", "URL", "SHOT", "SALARY"]
    headers.extend(["STATUS", "COMMENT"])

    assert ai_parser.field_headers(headers, screen_position=6) == [
        "SUMMARY",
        "URL",
        "SALARY",
    ]


def test_draft_fields_skip_service_columns() -> None:
    """draft_fields: поля черновика по шапке + SCREEN, без служебных."""
    draft = AiNoteDraft(
        fields={"SUMMARY": "Text", "URL": "https://x", "COMMENT": "ignored"},
        screen="fid",
    )

    assert ai_parser.draft_fields(draft) == {
        "SUMMARY": "Text",
        "URL": "https://x",
        "SCREEN": "fid",
    }


# --- Тесты: SSRF в fetch_page и бюджет каскада ---


class _Response:
    """Двойник ответа ``requests``: статус, заголовки и HTML-текст."""

    def __init__(
        self,
        status_code: int = 200,
        text: str = "",
        headers: dict[str, str] | None = None,
    ) -> None:
        self.status_code = status_code
        self.text = text
        self.headers = headers or {}

    def raise_for_status(self) -> None:
        """Только успешный ответ доходит до разбора HTML."""
        if self.status_code >= 400:
            raise RuntimeError(f"{self.status_code}: request failed")


@pytest.fixture()
def blocked_requests(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    """Запросы requests подменены: небезопасный URL не должен их вызвать."""
    import requests

    calls: list[Any] = []

    def _get(_session: Any, *args: Any, **kwargs: Any) -> _Response:
        calls.append((args, kwargs))
        return _Response(text="<title>Secret</title><p>body</p>")

    monkeypatch.setattr(requests.Session, "get", _get)
    return calls


@pytest.mark.parametrize(
    "url",
    [
        pytest.param("http://127.0.0.1:8080", id="loopback-ip"),
        pytest.param("http://localhost/admin", id="localhost"),
        pytest.param(
            "http://169.254.169.254/latest/meta-data/", id="link-local-metadata"
        ),
        pytest.param("http://[::1]/", id="ipv6-loopback"),
        pytest.param("http://224.0.0.1/", id="multicast"),
        pytest.param("http://192.0.2.1/", id="reserved"),
        pytest.param("file:///etc/passwd", id="file-scheme"),
        pytest.param("http://10.0.0.1/", id="private-ip"),
        pytest.param("ftp://example.com/", id="ftp-scheme"),
        pytest.param("http:///no-host", id="empty-host"),
    ],
)
def test_fetch_page_blocks_unsafe_urls(blocked_requests: list[Any], url: str) -> None:
    """Localhost, приватные/link-local IP и file:// не доходят до requests.get."""
    assert _is_safe_public_url(url) is False

    assert ai_parser.fetch_page(url) == ("", "")
    assert blocked_requests == []


def test_is_safe_public_url_fails_on_dns_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Сбой DNS — тоже небезопасный адрес: запрос делать нельзя."""

    def _broken(*args: Any, **kwargs: Any) -> Any:
        raise socket.gaierror("Name or service not known")

    monkeypatch.setattr(ai_parser.socket, "getaddrinfo", _broken)

    assert _is_safe_public_url("https://example.com/page") is False


def test_fetch_page_blocks_redirect_to_private_ip(
    monkeypatch: pytest.MonkeyPatch, blocked_requests: list[Any]
) -> None:
    """Редирект на 169.254.169.254 блокируется: второй запрос не делается."""
    import requests

    def _getaddrinfo(host: str, port: int, *args: Any, **kwargs: Any) -> list[Any]:
        """Имена резолвятся в публичный IP, а IP-литералы — сами в себя."""
        try:
            address = str(ipaddress.ip_address(host))
        except ValueError:
            address = "93.184.216.34"
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, port))]

    def _get(_session: Any, url: str, **kwargs: Any) -> _Response:
        blocked_requests.append((url, kwargs))
        return _Response(
            status_code=302, headers={"Location": "http://169.254.169.254/"}
        )

    monkeypatch.setattr(ai_parser.socket, "getaddrinfo", _getaddrinfo)
    monkeypatch.setattr(requests.Session, "get", _get)

    assert ai_parser.fetch_page("https://example.com/post") == ("", "")
    assert [call[0] for call in blocked_requests] == ["https://example.com/post"]
    # Редиректы не глотает requests: только явный запрос без автоследования.
    assert blocked_requests[0][1]["allow_redirects"] is False


def test_fetch_page_pins_checked_ip_and_preserves_host_and_tls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Безопасный DNS-ответ становится адресом сокета, Host и TLS остаются hostname."""
    import requests

    resolved: list[str] = []
    connected: list[tuple[str, int]] = []
    pools: list[Any] = []

    def _resolve(host: str, port: int, *args: Any, **kwargs: Any) -> list[Any]:
        resolved.append(host)
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]

    def _connect(address: tuple[str, int], *args: Any, **kwargs: Any) -> object:
        connected.append(address)
        return object()

    def _get(session: Any, url: str, **kwargs: Any) -> _Response:
        adapter = session.get_adapter(url)
        pool = adapter.get_connection(url)
        pools.append(pool)
        connection = pool.ConnectionCls(host=pool.host, port=pool.port, **pool.conn_kw)
        # Session.get подменён; локально вызываем приватный метод пула,
        # чтобы без сети проверить адрес, переданный реальному сокетному слою.
        assert connection._new_conn() is not None
        assert kwargs["headers"]["Host"] == "example.com"
        return _Response(text="<title>Safe</title><p>Page body</p>")

    monkeypatch.setattr(ai_parser.socket, "getaddrinfo", _resolve)
    monkeypatch.setattr(ai_parser, "create_connection", _connect)
    monkeypatch.setattr(requests.Session, "get", _get)

    assert ai_parser.fetch_page("https://example.com/article") == (
        "Safe",
        "Page body",
    )
    assert resolved == ["example.com"]
    assert connected == [("93.184.216.34", 443)]
    pool = pools[0]
    assert pool.host == "example.com"
    assert pool.assert_hostname == "example.com"
    assert pool.conn_kw["server_hostname"] == "example.com"
    assert pool.cert_reqs == ai_parser.ssl.CERT_REQUIRED


def test_fetch_page_does_not_reresolve_after_dns_rebinding(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Повторный DNS-ответ с приватным IP не влияет: домен разрешён лишь однажды."""
    import requests

    answers: list[str] = []
    connected: list[tuple[str, int]] = []

    def _resolve(host: str, port: int, *args: Any, **kwargs: Any) -> list[Any]:
        answer = "93.184.216.34" if not answers else "127.0.0.1"
        answers.append(answer)
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (answer, port))]

    def _connect(address: tuple[str, int], *args: Any, **kwargs: Any) -> object:
        connected.append(address)
        return object()

    def _get(session: Any, url: str, **kwargs: Any) -> _Response:
        pool = session.get_adapter(url).get_connection(url)
        connection = pool.ConnectionCls(host=pool.host, port=pool.port, **pool.conn_kw)
        connection._new_conn()
        return _Response(text="<title>Public</title>")

    monkeypatch.setattr(ai_parser.socket, "getaddrinfo", _resolve)
    monkeypatch.setattr(ai_parser, "create_connection", _connect)
    monkeypatch.setattr(requests.Session, "get", _get)

    assert ai_parser.fetch_page("https://example.com/") == ("Public", "")
    assert answers == ["93.184.216.34"]
    assert connected == [("93.184.216.34", 443)]


def test_fetch_page_rejects_mixed_public_and_private_dns_answers(
    monkeypatch: pytest.MonkeyPatch, blocked_requests: list[Any]
) -> None:
    """Любой небезопасный адрес среди DNS-ответов блокирует весь hostname."""

    def _mixed_answers(host: str, port: int, *args: Any, **kwargs: Any) -> list[Any]:
        return [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.1", port)),
        ]

    monkeypatch.setattr(ai_parser.socket, "getaddrinfo", _mixed_answers)

    assert ai_parser.fetch_page("https://example.com/") == ("", "")
    assert blocked_requests == []


def test_parse_stops_on_exhausted_cascade_budget(
    monkeypatch: pytest.MonkeyPatch, ai_client: UseAi
) -> None:
    """Исчерпан CASCADE_TIMEOUT: перебор моделей прекращается, таймаут урезан."""
    ai_client["error"] = "503: service unavailable"
    calls = ai_client["calls"]
    # Часы: старт 0, перед 1-й моделью осталось 20с, перед 2-й — бюджет кончился.
    clock = iter([0.0, 40.0, ai_parser.CASCADE_TIMEOUT + 1.0])
    monkeypatch.setattr(ai_parser.time, "monotonic", lambda: next(clock))

    with pytest.raises(RuntimeError, match="503"):
        AiNoteParser(
            _client(ai_client), "first-model", fallback_models=("second-model",)
        ).parse("Forwarded text")

    assert [call["model"] for call in calls] == ["first-model"]
    assert calls[0]["timeout"] == min(ai_parser.MODEL_TIMEOUT, 20.0)


def test_parse_passes_model_timeout_by_default(ai_client: UseAi) -> None:
    """Свежий бюджет: каждый запрос ограничен MODEL_TIMEOUT."""
    AiNoteParser(_client(ai_client), "test-model", fallback_models=()).parse(
        "Forwarded text"
    )

    assert ai_client["calls"][0]["timeout"] == ai_parser.MODEL_TIMEOUT


# --- Репозиторий: правила разбора из таблицы ---


@pytest.mark.parametrize(
    ("row", "expected"),
    [
        pytest.param(["", "", "AI_PROMT", "Use $", "", "", ""], "Use $", id="by-title"),
        pytest.param(["", "AI_PROMT", "Rules", "", "5$", "", ""], "5$", id="by-source"),
        pytest.param(["", "Blog", "Note", "", "", "", ""], "", id="no-prompt-row"),
    ],
)
def test_get_ai_prompt_reads_service_row(row: list[str], expected: str) -> None:
    """get_ai_prompt: строка AI_PROMT по TITLE/SOURCE, текст из DESCRIPTION."""
    repo, _ = repo_for([row])

    assert repo.get_ai_prompt() == expected


# --- Сценарий ---


@pytest.mark.parametrize("via_command", [True, False], ids=["command", "button"])
def test_ai_note_entry_points_share_scenario(
    use_repo: UseRepo,
    monkeypatch: pytest.MonkeyPatch,
    via_command: bool,
) -> None:
    """«/ai_note» и «✨ AI Note» — один хендлер: один экран и одно состояние."""
    monkeypatch.setattr(ai_note_handler, "has_ai_key", lambda: True)
    repo, _ = repo_for([note_row("1", "Blog", "a")])
    use_repo(repo)
    state = FakeState()
    trigger = message("/ai_note", user_id=1) if via_command else callback(Cb.AI_NOTE)

    asyncio.run(ai_note_handler.start_ai_note(trigger, state))

    sent = trigger.sent if via_command else trigger.message.sent
    assert buttons.AI_NOTE_PROMPT in sent[-1]["text"]
    assert state.state == ai_note_handler.AiStates.wait_message


@pytest.mark.parametrize("via_command", [True, False], ids=["command", "button"])
def test_ai_note_entry_points_explain_missing_key(
    use_repo: UseRepo,
    monkeypatch: pytest.MonkeyPatch,
    via_command: bool,
) -> None:
    """Без единого ключа (в т.ч. только резервного) экран просит настроить ключ."""
    monkeypatch.setattr(ai_note_handler, "has_ai_key", lambda: False)
    monkeypatch.setenv("BACKUP_AI_API_KEY", "test-key")
    monkeypatch.delenv("AI_API_KEY", raising=False)
    repo, _ = repo_for([note_row("1", "Blog", "a")])
    use_repo(repo)
    state = FakeState()
    trigger = message("/ai_note", user_id=1) if via_command else callback(Cb.AI_NOTE)

    asyncio.run(ai_note_handler.start_ai_note(trigger, state))

    sent = trigger.sent if via_command else trigger.message.sent
    assert buttons.AI_NO_KEY in sent[-1]["text"]
    assert state.state is None


def test_ai_note_draft_from_text_then_save(
    use_repo: UseRepo, monkeypatch: pytest.MonkeyPatch, ai_client: UseAi
) -> None:
    """Текст ➔ «✨ AI Draft» с кнопками ➔ «✅ Save» пишет поля и карточку."""
    headers = [*NOTES_HEADERS[:-1], "PRICE", NOTES_HEADERS[-1]]
    _, sheet, state = _setup_ai(monkeypatch, ai_client, use_repo, headers=headers)
    draft_message = _draft(state, "Some forwarded text")

    analyzing, draft = draft_message.sent[0], draft_message.sent[-1]
    assert analyzing["text"] == buttons.AI_ANALYZING
    # Пользовательская колонка (PRICE) видна в предпросмотре до сохранения.
    assert all(
        part in draft["text"] for part in ("AI title", "AI text", "<b>PRICE:</b> 10$")
    )

    assert [button.text for button in flat(draft["reply_markup"])] == [
        buttons.AI_SAVE,
        buttons.AI_CHANGE_SOURCE,
        buttons.AI_EDIT_TITLE,
        buttons.CANCEL,
    ]

    save = callback(Cb.AI_SAVE)
    asyncio.run(ai_note_handler.cb_ai_save(save, state))

    # Новая заметка ищется по её заголовку, а не по позиции в листе.
    row = _row_with_title(sheet, "AI title")
    assert row["SOURCE"] == "Blog"
    assert row["DESCRIPTION"] == "AI text" and row["PRICE"] == "10$"
    assert "AI title" in save.message.sent[-1]["text"]
    assert state.state is None


def test_ai_note_warns_about_duplicate_but_saves(
    use_repo: UseRepo, monkeypatch: pytest.MonkeyPatch, ai_client: UseAi
) -> None:
    """Нормализованный дубль вызывает предупреждение, но заметка сохраняется."""
    existing = note_row("1", "Blog", "  AI   title ")
    repo, sheet, state = _setup_ai(monkeypatch, ai_client, use_repo, rows=[existing])
    _draft(state, "Some forwarded text")

    save = callback(Cb.AI_SAVE)
    asyncio.run(ai_note_handler.cb_ai_save(save, state))

    matches = [
        row for row in rows_by_header(sheet) if row["TITLE"].strip() == "AI title"
    ]
    assert len(matches) == 1
    assert len(rows_by_header(sheet)) == 2
    assert "⚠️ This may duplicate" in save.message.sent[0]["text"]
    assert buttons.NOTE_SAVED in save.message.sent[0]["text"]


def test_ai_note_follows_renamed_and_new_columns(
    use_repo: UseRepo, monkeypatch: pytest.MonkeyPatch, ai_client: UseAi
) -> None:
    """DESCRIPTION ➔ SUMMARY + новая SALARY: промпт, предпросмотр и запись."""
    ai_client["reply"] = (
        '{"source": "Blog", "title": "Raise", '
        '"fields": {"SUMMARY": "New role", "SALARY": "100k"}}'
    )
    headers = [
        "ID",
        "SOURCE",
        "TITLE",
        "SUMMARY",
        "URL",
        "SCREEN",
        "SALARY",
        "COMMENT",
    ]
    _, sheet, state = _setup_ai(monkeypatch, ai_client, use_repo, headers=headers)
    draft_message = _draft(state, "I got a raise")

    system = ai_client["calls"][-1]["messages"][0]["content"]
    assert '"SUMMARY": "..."' in system and '"SALARY": "..."' in system
    text = draft_message.sent[-1]["text"]
    assert all(
        part in text for part in ("<b>SUMMARY:</b> New role", "<b>SALARY:</b> 100k")
    )
    assert text.index("<b>SUMMARY:</b>") < text.index("<b>SALARY:</b>")

    asyncio.run(ai_note_handler.cb_ai_save(callback(Cb.AI_SAVE), state))

    row = _row_with_title(sheet, "Raise")
    assert row["SUMMARY"] == "New role" and row["SALARY"] == "100k"


def test_ai_note_photo_saves_file_id_into_screen(
    use_repo: UseRepo, monkeypatch: pytest.MonkeyPatch, ai_client: UseAi
) -> None:
    """Фото: file_id самого большого размера пишется в SCREEN при сохранении."""
    _, sheet, state = _setup_ai(monkeypatch, ai_client, use_repo)
    photo_message = message("", user_id=1)
    photo_message.photo = [_Photo("small"), _Photo("big_file_id")]

    asyncio.run(ai_note_handler.got_ai_message(photo_message, state))
    asyncio.run(ai_note_handler.cb_ai_save(callback(Cb.AI_SAVE), state))

    assert _row_with_title(sheet, "AI title")["SCREEN"] == "big_file_id"
    assert photo_message.bot.downloaded[-1].file_id == "big_file_id"


def test_ai_note_link_uses_page_title(
    use_repo: UseRepo, monkeypatch: pytest.MonkeyPatch, ai_client: UseAi
) -> None:
    """Ссылка: бот загружает страницу (через ``fetch_page``) и разбирает её."""
    seen: list[str] = []
    monkeypatch.setattr(
        ai_parser,
        "fetch_page",
        lambda url: (seen.append(url) or "Page title", "Page body"),
    )
    _, _, state = _setup_ai(monkeypatch, ai_client, use_repo)

    link_message = _draft(state, "https://example.com/post")

    assert seen == ["https://example.com/post"]
    assert all(
        part in link_message.sent[-1]["text"] for part in ("AI Draft", "AI title")
    )


def test_ai_note_change_source_updates_draft(
    use_repo: UseRepo, monkeypatch: pytest.MonkeyPatch, ai_client: UseAi
) -> None:
    """«🗂 Change source»: выбор из списка меняет SOURCE черновика."""
    rows = [note_row("1", "Blog", "a"), note_row("2", "YouTube", "b")]
    _, sheet, state = _setup_ai(monkeypatch, ai_client, use_repo, rows=rows)
    _draft(state, "Some forwarded text")

    switch = callback(Cb.AI_SOURCE)
    asyncio.run(ai_note_handler.cb_ai_source(switch, state))
    texts = [button.text for button in flat(switch.message.sent[-1]["reply_markup"])]

    assert texts[:2] == ["🗂 Blog", "🗂 YouTube"]
    asyncio.run(ai_note_handler.cb_ai_pick_source(callback(Cb.ai_source(0)), state))
    asyncio.run(ai_note_handler.cb_ai_save(callback(Cb.AI_SAVE), state))
    assert _row_with_title(sheet, "AI title")["SOURCE"] == "Blog"


def test_ai_note_new_source_from_draft(
    use_repo: UseRepo, monkeypatch: pytest.MonkeyPatch, ai_client: UseAi
) -> None:
    """Кнопка «➕ New source» в черновике добавляет источник и меняет SOURCE."""
    _, sheet, state = _setup_ai(monkeypatch, ai_client, use_repo)
    _draft(state, "Some forwarded text")
    asyncio.run(ai_note_handler.cb_ai_source(callback(Cb.AI_SOURCE), state))
    asyncio.run(ai_note_handler.cb_add_ai_source(callback(Cb.SRC_ADD), state))

    name_message = message("Podcast", user_id=1)
    asyncio.run(ai_note_handler.got_ai_message(name_message, state))

    assert name_message.sent[0]["text"] == buttons.SOURCE_ADDED.format(source="Podcast")
    assert "<b>AI Draft</b>" in name_message.sent[-1]["text"]
    asyncio.run(ai_note_handler.cb_ai_save(callback(Cb.AI_SAVE), state))
    assert _row_with_title(sheet, "AI title")["SOURCE"] == "Podcast"


def test_ai_note_edit_title_before_save(
    use_repo: UseRepo, monkeypatch: pytest.MonkeyPatch, ai_client: UseAi
) -> None:
    """«✏️ Edit title»: свой заголовок попадает в предпросмотр и в таблицу."""
    _, sheet, state = _setup_ai(monkeypatch, ai_client, use_repo)
    _draft(state, "Some forwarded text")
    asyncio.run(ai_note_handler.cb_ai_title(callback(Cb.AI_TITLE), state))

    title_message = message("My title", user_id=1)
    asyncio.run(ai_note_handler.got_ai_message(title_message, state))
    asyncio.run(ai_note_handler.cb_ai_save(callback(Cb.AI_SAVE), state))

    assert "<b>TITLE:</b> My title" in title_message.sent[-1]["text"]
    assert _row_with_title(sheet, "My title") is not None


def test_ai_note_broken_model_answer_is_reported(
    use_repo: UseRepo, monkeypatch: pytest.MonkeyPatch, ai_client: UseAi
) -> None:
    """Модель ответила без JSON: пользователь видит AI_FAILED, лист не тронут."""
    ai_client["reply"] = "Sorry, no JSON"
    _, sheet, state = _setup_ai(monkeypatch, ai_client, use_repo)
    broken_message = _draft(state, "Some forwarded text")

    assert broken_message.sent[-1]["text"] == buttons.AI_FAILED
    assert len(sheet.rows) == 2


def test_ai_note_photo_on_text_model_hints_vision(
    use_repo: UseRepo, monkeypatch: pytest.MonkeyPatch, ai_client: UseAi
) -> None:
    """Модель без vision отвергла фото — подсказка про Vision в AI_MODEL."""
    ai_client["error"] = "400: This model does not support image_url input"
    _, sheet, state = _setup_ai(monkeypatch, ai_client, use_repo)
    photo_message = message("", user_id=1)
    photo_message.photo = [_Photo("big_file_id")]

    asyncio.run(ai_note_handler.got_ai_message(photo_message, state))

    assert photo_message.sent[-1]["text"] == buttons.AI_NO_VISION
    assert "AI_MODEL" in buttons.AI_NO_VISION
    assert len(sheet.rows) == 2


def test_ai_note_draft_shows_model_caption(
    use_repo: UseRepo, monkeypatch: pytest.MonkeyPatch, ai_client: UseAi
) -> None:
    """В предпросмотре черновика видна подпись 🤖 <i>Model: …</i> сработавшей пары."""
    _, _, state = _setup_ai(monkeypatch, ai_client, use_repo)
    draft_message = _draft(state, "Some forwarded text")

    preview = draft_message.sent[-1]["text"]
    caption = buttons.AI_MODEL_LABEL.format(model=f"{PROVIDER_GOOGLE}/test-model")

    assert caption in preview
    # Подпись идёт после полей черновика, а не вместо них.
    assert preview.index("AI title") < preview.index(caption)


def test_ai_note_link_draft_without_model_hides_caption(
    use_repo: UseRepo, monkeypatch: pytest.MonkeyPatch, ai_client: UseAi
) -> None:
    """Ссылка-заглушка (никто не вернул JSON) — подписи модели в предпросмотре нет."""
    ai_client["reply"] = "Sorry, I cannot open this link."
    monkeypatch.setattr(ai_parser, "fetch_page", lambda url: ("", ""))
    _, _, state = _setup_ai(monkeypatch, ai_client, use_repo)

    link_message = _draft(state, "https://lnkd.in/eAbCdEf")

    preview = link_message.sent[-1]["text"]
    assert "https://lnkd.in/eAbCdEf" in preview
    assert buttons.AI_MODEL_LABEL.split("{")[0] not in preview
