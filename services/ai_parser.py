"""
AI-разбор сообщения в черновик заметки (✨ AI Note).

Модуль делает три вещи и ничего не знает про Telegram и Google Sheets:

* по ссылке достаёт заголовок и текст веб-страницы (``fetch_page``);
* собирает черновик ``AiNoteDraft`` строгим JSON-разбором ответа модели
  (``AiNoteParser``);
* готовит черновик к записи: ``draft_fields`` — колонка -> значение.

Разбор трёхступенчатый: Google AI Studio ➔ резерв OpenRouter ➔ резерв Cohere.
Внутри провайдера перебираются модели, первая удачная ступень выигрывает,
а имя сработавшей пары провайдер/модель хранится в ``AiNoteDraft.model_name``.
Фото разбирает только Google AI Studio (у резервов нет проверенных
Vision-моделей).

Запросы модели — синхронные (``OpenAI`` идёт в поток из хендлера), а какая
именно ступень работает, выбрано при сборке парсера (``ai_service``),
поэтому тесты подставляют свой ``client`` и в сеть не ходят.
"""

from __future__ import annotations

import base64
import ipaddress
import json
import logging
import re
import socket
import ssl
import time
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Any, Iterator, Protocol, Sequence, cast
from urllib.parse import urljoin, urlparse

import requests
from requests.adapters import HTTPAdapter
from urllib3.connection import HTTPConnection, HTTPSConnection
from urllib3.connectionpool import HTTPConnectionPool, HTTPSConnectionPool
from urllib3.exceptions import NewConnectionError
from urllib3.util.connection import create_connection

logger = logging.getLogger(__name__)

__all__ = [
    "AI_PROMPT_HEADER",
    "CASCADE_TIMEOUT",
    "DEFAULT_BACKUP2_BASE_URL",
    "DEFAULT_BACKUP2_MODELS",
    "DEFAULT_BACKUP_BASE_URL",
    "DEFAULT_BACKUP_MODEL",
    "DEFAULT_FALLBACK_MODELS",
    "DEFAULT_VISION_MODELS",
    "MODEL_TIMEOUT",
    "PAGE_TEXT_LIMIT",
    "PAGE_TIMEOUT",
    "RAW_PREVIEW_LIMIT",
    "AiClient",
    "AiDraftError",
    "AiNoteDraft",
    "AiNoteParser",
    "AiProvider",
    "AiVisionError",
    "SERVICE_HEADERS",
    "draft_fields",
    "extract_json",
    "fetch_page",
    "field_headers",
    "is_vision_error",
    "model_label",
    "page_kind",
    "split_models",
    "system_prompt",
]

#: Имя основного провайдера: Google AI Studio (OpenAI-совместимый API).
PROVIDER_GOOGLE = "Google AI Studio"
#: Резервы каскада — включаются только при своих ключах.
PROVIDER_OPENROUTER = "OpenRouter"
PROVIDER_COHERE = "Cohere"

#: Модели Google AI Studio, когда ``AI_MODEL`` не задан: пробуются по порядку.
DEFAULT_FALLBACK_MODELS = (
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemma-4-26b-a4b-it",
    "gemma-4-31b-it",
    "gemini-3.8-flash",
    "gemini-3.6-flash",
    "gemini-3-flash",
)
#: Модели Google AI Studio для фото: только они читают изображения.
DEFAULT_VISION_MODELS = (
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-3-flash",
)

#: Первый резерв: OpenRouter (бесплатный пул моделей).
DEFAULT_BACKUP_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_BACKUP_MODEL = "openrouter/free"
#: Второй резерв: Cohere через его OpenAI-совместимый эндпоинт.
DEFAULT_BACKUP2_BASE_URL = "https://api.cohere.com/compatibility/v1"
DEFAULT_BACKUP2_MODELS = (
    "command-a-plus-05-2026",
    "command-a-03-2025",
    "command-r7b-12-2024",
    "command-r-plus-08-2024",
)

#: Таймаут одного запроса к модели, секунды.
MODEL_TIMEOUT = 45.0
#: Общий бюджет на весь каскад моделей (Google ➔ OpenRouter ➔ Cohere).
#: Один зависший провайдер не должен съедать время всех оставшихся шагов.
CASCADE_TIMEOUT = 60.0

#: Сколько символов ответа модели кладём в текст ошибки и в лог.
RAW_PREVIEW_LIMIT = 150

#: Заголовок секции кастомных правил в системном промпте.
AI_PROMPT_HEADER = "CUSTOM RULES FROM THE USER TABLE:"

#: Язык заметок по умолчанию: правила таблицы (``AI_PROMT``) важнее.
DEFAULT_LANGUAGE = (
    "Write title and all text field values in Russian by default, "
    "unless the custom rules below say otherwise. Keep links, contacts, "
    "numbers and original brand or technology names untranslated."
)

#: Таймаут загрузки страницы по ссылке, секунды.
PAGE_TIMEOUT = 10.0
#: Сколько редиректов разрешаем пройти, проверяя каждый адрес на SSRF.
_MAX_REDIRECTS = 3
_REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
#: Сколько символов страницы отдаём модели: остальное всё равно не нужно.
PAGE_TEXT_LIMIT = 4000
#: Служебные колонки листа: их заполняет не модель, а сам сценарий
#: (STATUS ставится кнопками в карточке).
SERVICE_HEADERS = {"ID", "SOURCE", "TITLE", "SCREEN", "STATUS", "COMMENT"}
#: Служебные ключи ответа модели — это не колонки листа.
_META_KEYS = {"source", "title", "fields", "extra_fields", "screen"}
#: Начало ссылки: по нему отличаем ссылку от пересланного текста.
_URL_RE = re.compile(r"^https?://", re.IGNORECASE)
_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)
_TAG_RE = re.compile(r"<[^>]+>")


# --- Двойники и протоколы ---


class _Message(Protocol):
    """Ответ модели: нужен только ``.content`` (текст или None)."""

    content: str | None


class _Choice(Protocol):
    """Один вариант ответа модели."""

    message: _Message


class _Completion(Protocol):
    """Ответ chat.completions.create."""

    choices: Sequence[_Choice]


class AiClient(Protocol):
    """Минимальный клиент модели: достаточно ``chat.completions.create``."""

    chat: Any


@dataclass(frozen=True)
class AiProvider:
    """Одна ступень каскада: клиент провайдера и порядок проб моделей.

    ``vision_models`` — модели для фото (только у Google AI Studio);
    такие шаги срабатывают, если модель из ``models`` не отдала черновик.
    """

    name: str
    client: AiClient
    models: tuple[str, ...]
    vision_models: tuple[str, ...] = ()

    def steps(self, image: bytes | None) -> Iterator[str]:
        """Модели этой ступени по порядку — без повторов, с vision для фото."""
        candidates = self.models
        if image is not None:
            candidates = (*candidates, *self.vision_models)
        seen: set[str] = set()
        for model in candidates:
            if model and model not in seen:
                seen.add(model)
                yield model


class AiDraftError(ValueError):
    """Модель вернула не тот ответ — черновик собрать нельзя."""


class AiVisionError(AiDraftError):
    """Модель не умеет читать картинки — нужна Vision-модель в ``AI_MODEL``."""


#: Признаки того, что модель отвергла изображение (текст ошибки провайдера).
_VISION_MARKERS = (
    "image_url",
    "image input",
    "does not support image",
    "doesn't support image",
    "no vision",
    "vision",
    "multimodal",
    "not a multimodal",
)


def is_vision_error(error: Exception) -> bool:
    """Ошибка провайдера именно из-за картинки (модель без поддержки vision)."""
    text = str(error).lower()
    return any(marker in text for marker in _VISION_MARKERS)


#: Ошибки API, после которых имеет смысл сразу пробовать следующую модель:
#: провайдер не знает модели (404/400), ключ не принят (401), квота или
#: лимит (429), сбой 5xx, таймаут, обрыв соединения. Всё это — повод перейти
#: к следующему шагу, а не падать со сценарием. Класс ищется по имени в MRO
#: (``openai`` импортируется только реальным клиентом), поэтому модуль
#: остаётся независимым от SDK.
_RETRYABLE_ERRORS = (
    "APIError",
    "APIStatusError",
    "APIConnectionError",
    "APITimeoutError",
    "Timeout",
    "ConnectionError",
)
#: HTTP-статусы недоступности провайдера: часто приезжают текстом внутри
#: ``RuntimeError`` (фейки тестов, обёртки провайдеров) — самое время
#: переключить модель/провайдера.
_RETRYABLE_STATUSES = ("400", "401", "404", "429", "500", "502", "503", "504")
#: Номер статуса в тексте ошибки: границы — цифры не из чужого числа.
_STATUS_RE = re.compile(r"(?<!\d)(?:" + "|".join(_RETRYABLE_STATUSES) + r")(?!\d)")


def split_models(value: str, fallback: Sequence[str] = ()) -> tuple[str, ...]:
    """
    Модели из строки (``"a,b; c"``) плюс запасной список — без потерь.

    Переменная окружения ``AI_MODEL=one,two`` задаёт порядок проб внутри
    провайдера, а ``fallback`` (обычно ``DEFAULT_FALLBACK_MODELS``) дописывается
    ПОСЛЕ неё: настроенная модель не теряется, а встроенный список остаётся
    резервом. Дубликаты убираются с сохранением порядка.
    """
    names = [name.strip() for name in re.split(r"[,;\s]+", value or "") if name.strip()]
    models: list[str] = []
    for name in (*names, *(str(item).strip() for item in fallback)):
        if name and name not in models:
            models.append(name)
    return tuple(models)


def model_label(name: str, model: str) -> str:
    """Подпись сработавшей ступени: ``Google AI Studio/gemini-3-flash``."""
    return f"{name}/{model}" if model else name


def _is_retryable(error: Exception) -> bool:
    """
    Стоит ли молча перейти к следующей модели/провайдеру.

    True — ошибка API (404/400/401/429/5xx), таймаут или сетевое падение:
    лог получает предупреждение с провайдером и моделью, а сценарий идёт
    дальше по каскаду. ``RuntimeError`` (фейки тестов и обёртки провайдеров)
    тоже ретраится, если в тексте есть HTTP-статус недоступности или
    ``timeout``. False — всё остальное (ошибка, видная пользователю).
    """
    mro = {cls.__name__ for cls in type(error).__mro__}
    if not mro.isdisjoint(_RETRYABLE_ERRORS) or isinstance(error, OSError):
        return True
    if not isinstance(error, RuntimeError):
        return False
    text = str(error).lower()
    return _STATUS_RE.search(text) is not None or "timeout" in text


def field_headers(
    headers: Sequence[str], screen_position: int | None = None
) -> list[str]:
    """
    Заполняемые AI колонки листа — в порядке шапки.

    Убираем служебные ``ID``/``SOURCE``/``TITLE``/``STATUS``/``COMMENT`` и колонку
    скриншотов: даже если её переименовали, она узнаётся по штатной позиции
    (``screen_position`` из ``screen_slot_index``). Новые колонки пользователя
    (``SUMMARY``, ``SALARY``, ...) попадают в схему без правок кода.
    """
    columns: list[str] = []
    for index, header in enumerate(headers, start=1):
        name = header.strip()
        if not name or name.upper() in SERVICE_HEADERS:
            continue
        if index == screen_position:
            continue
        columns.append(name)
    return columns


def system_prompt(
    sources: Sequence[str] = (),
    columns: Sequence[str] = (),
    ai_prompt: str = "",
) -> str:
    """
    Системный промпт: схема ответа, источники, колонки и кастомные правила.

    Схема строится из актуальных заголовков листа (``columns``), поэтому
    переименованная или добавленная колонка сразу видна модели. ``ai_prompt`` —
    текст служебной строки ``AI_PROMT``: его дописываем отдельной секцией.
    """
    schema = "{" + ", ".join(f'"{column}": "..."' for column in columns) + "}"
    lines = [
        "You turn one user message into a note draft.",
        "Answer with a strict JSON object and nothing else:",
        '{"source": "...", "title": "...", "fields": ' + schema + "}",
        "Never reply with apologies, explanations or questions.",
        "Never say that you cannot open the link or have no internet access.",
        "A message may be a bare URL without page text: still answer with JSON.",
        "Then put the link itself into the url field and a short title derived "
        "from the domain or the URL path into title.",
        "Omit any field you cannot infer from the message or the page text.",
        "Choose source from the existing list, otherwise invent a short one.",
        "Use fields only for these columns: "
        + (", ".join(columns) if columns else "(none)"),
        "Leave a field out when the message has no value for it.",
        DEFAULT_LANGUAGE,
    ]
    if sources:
        lines.append("Existing sources: " + ", ".join(sources))
    if ai_prompt:
        lines.extend([AI_PROMPT_HEADER, ai_prompt])
    return "\n".join(lines)


@dataclass
class AiNoteDraft:
    """Черновик заметки: то, что предлагается пользователю на предпросмотре."""

    source: str = ""
    title: str = ""
    #: Заполненные колонки листа: имя из шапки -> значение (без служебных).
    fields: dict[str, str] = field(default_factory=dict)
    #: file_id фото Telegram для колонки SCREEN (в модель уходит сама картинка).
    screen: str = ""
    #: Сработавшая ступень каскада: ``"<провайдер>/<модель>"`` (или пусто).
    model_name: str = ""


# --- Ссылки ---


def page_kind(text: str) -> str:
    """'link' — если текст это одна ссылка ``http(s)://``, иначе 'text'."""
    return "link" if _URL_RE.match((text or "").strip()) else "text"


def _clean_html(raw: str) -> tuple[str, str]:
    """(заголовок <title>, текст страницы без скриптов и тегов)."""
    parser = _PageParser()
    try:
        parser.feed(raw)
        parser.close()
    except Exception:  # битый HTML: берём то, что успели разобрать
        pass
    text = " ".join(parser.chunks)
    text = _TAG_RE.sub(" ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return " ".join(parser.title.split()), text


class _PageParser(HTMLParser):
    """Вытягивает <title> и видимый текст, молча пропуская script/style."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.chunks: list[str] = []
        self._in_title = False
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "title":
            self._in_title = True
        elif tag in {"script", "style", "noscript"}:
            self._skip_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False
        elif tag in {"script", "style", "noscript"} and self._skip_depth:
            self._skip_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data
        elif not self._skip_depth:
            self.chunks.append(data)


def _resolve_safe_public_ips(url: str) -> tuple[str, ...]:
    """Разрешённые IP для URL; пустой результат означает запрет запроса."""
    try:
        parsed = urlparse((url or "").strip())
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
        ):
            return ()
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        try:
            infos = socket.getaddrinfo(parsed.hostname, port, proto=socket.IPPROTO_TCP)
        except socket.gaierror:
            return ()
        if not infos:
            return ()
        addresses: list[str] = []
        for info in infos:
            raw_address = info[4][0]
            if not isinstance(raw_address, str):
                return ()
            address = raw_address.split("%", 1)[0]
            try:
                ip = ipaddress.ip_address(address)
            except ValueError:
                return ()
            if (
                not ip.is_global
                or ip.is_private
                or ip.is_loopback
                or ip.is_link_local
                or ip.is_multicast
                or ip.is_reserved
                or ip.is_unspecified
            ):
                return ()
            normalized = str(ip)
            if normalized not in addresses:
                addresses.append(normalized)
        return tuple(addresses)
    except ValueError:  # некорректный порт/URL
        return ()


def _is_safe_public_url(url: str) -> bool:
    """Безопасен ли адрес для запроса: все DNS-ответы должны быть публичными."""
    return bool(_resolve_safe_public_ips(url))


class _PinnedConnectionMixin:
    """Соединяет сокет с уже проверенным IP, сохраняя исходный hostname."""

    def __init__(self, *args: Any, pinned_ip: str, **kwargs: Any) -> None:
        self._pinned_ip = pinned_ip
        super().__init__(*args, **kwargs)

    def _new_conn(self) -> Any:
        connection = cast(HTTPConnection, self)
        try:
            return create_connection(
                (self._pinned_ip, connection.port),
                connection.timeout,
                source_address=connection.source_address,
                socket_options=connection.socket_options,
            )
        except OSError as error:
            raise NewConnectionError(
                connection, f"Failed to establish a new connection: {error}"
            ) from error


class _PinnedHTTPConnection(_PinnedConnectionMixin, HTTPConnection):
    pass


class _PinnedHTTPSConnection(_PinnedConnectionMixin, HTTPSConnection):
    pass


class _PinnedHTTPConnectionPool(HTTPConnectionPool):
    ConnectionCls = _PinnedHTTPConnection


class _PinnedHTTPSConnectionPool(HTTPSConnectionPool):
    ConnectionCls = _PinnedHTTPSConnection


class _PinnedHTTPAdapter(HTTPAdapter):
    """Requests adapter with a pinned destination and hostname-based TLS."""

    def __init__(self, pinned_ip: str) -> None:
        super().__init__(pool_connections=1, pool_maxsize=1, max_retries=0)
        self._pinned_ip = pinned_ip

    def _pool(
        self,
        url: str,
        verify: bool | str = True,
        cert: Any = None,
    ) -> HTTPConnectionPool:
        parsed = urlparse(url)
        host = parsed.hostname
        if not host:
            raise requests.exceptions.InvalidURL("URL has no hostname")
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        if parsed.scheme == "https":
            pool_options: dict[str, Any] = {
                "assert_hostname": host,
                "server_hostname": host,
                "cert_reqs": ssl.CERT_REQUIRED if verify else ssl.CERT_NONE,
            }
            if isinstance(verify, str):
                pool_options["ca_certs"] = verify
            if cert:
                if isinstance(cert, tuple):
                    pool_options["cert_file"] = cert[0]
                    if len(cert) > 1:
                        pool_options["key_file"] = cert[1]
                else:
                    pool_options["cert_file"] = cert
            return _PinnedHTTPSConnectionPool(
                host,
                port=port,
                pinned_ip=self._pinned_ip,
                **pool_options,
            )
        return _PinnedHTTPConnectionPool(host, port=port, pinned_ip=self._pinned_ip)

    def get_connection(self, url: str, proxies: Any = None) -> HTTPConnectionPool:
        if proxies:
            raise requests.exceptions.InvalidURL("Proxies are not allowed")
        return self._pool(url)

    def get_connection_with_tls_context(
        self,
        request: Any,
        verify: bool | str,
        proxies: Any = None,
        cert: Any = None,
    ) -> HTTPConnectionPool:
        if proxies:
            raise requests.exceptions.InvalidURL("Proxies are not allowed")
        return self._pool(request.url, verify, cert)


def fetch_page(url: str) -> tuple[str, str]:
    """
    (заголовок, текст) веб-страницы по ссылке.

    Все DNS-ответы проверяются до запроса, а соединение закрепляется за одним
    из этих IP. Исходный hostname сохраняется для Host, TLS SNI и проверки
    сертификата; переменные окружения прокси отключены. Редиректы проходят
    ту же проверку заново. При ошибке сети или запрещённом адресе возвращает
    пустые строки: разбор продолжится по самой ссылке, бот не падает.
    """
    target = (url or "").strip()
    for _ in range(_MAX_REDIRECTS + 1):
        addresses = _resolve_safe_public_ips(target)
        if not addresses:
            return "", ""
        parsed = urlparse(target)
        host_header = parsed.hostname or ""
        if ":" in host_header:
            host_header = f"[{host_header}]"
        else:
            host_header = host_header.encode("idna").decode("ascii")
        if parsed.port is not None:
            host_header = f"{host_header}:{parsed.port}"
        headers = {
            "User-Agent": "Mozilla/5.0 (compatible; BigNoteBot/1.0)",
            "Host": host_header,
        }
        response = None
        last_error: Exception | None = None
        for address in addresses:
            try:
                with requests.Session() as session:
                    session.trust_env = False
                    session.mount(parsed.scheme + "://", _PinnedHTTPAdapter(address))
                    response = session.get(
                        target,
                        timeout=PAGE_TIMEOUT,
                        headers=headers,
                        allow_redirects=False,
                    )
                break
            except Exception as error:
                last_error = error
        if response is None:
            if last_error is not None:
                logger.debug("Could not fetch page %s: %s", target, last_error)
            return "", ""
        try:
            if getattr(response, "status_code", 200) in _REDIRECT_STATUSES:
                location = (getattr(response, "headers", {}) or {}).get("Location")
                if not location:
                    return "", ""
                target = urljoin(target, location)
                continue
            response.raise_for_status()
            title, text = _clean_html(response.text or "")
        except Exception as error:
            logger.debug("Could not process page %s: %s", target, error)
            return "", ""
        finally:
            close = getattr(response, "close", None)
            if callable(close):
                close()
        return title, text[:PAGE_TEXT_LIMIT]
    return "", ""


# --- Разбор ответа модели ---


def extract_json(raw: str) -> dict[str, Any]:
    """
    Строгий JSON из ответа модели.

    Модель иногда «заворачивает» объект в ```json ... ``` или добавляет
    пояснения вокруг: срезаем обёртку и берём подстроку от первой ``{``
    до последней ``}``. Любая другая форма — ``AiDraftError``.
    """
    text = (raw or "").strip()
    text = _FENCE_RE.sub("", text).strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise AiDraftError("AI returned no JSON object: " + text[:RAW_PREVIEW_LIMIT])
    try:
        data = json.loads(text[start : end + 1])
    except json.JSONDecodeError as error:
        raise AiDraftError(f"AI returned broken JSON: {error}") from error
    if not isinstance(data, dict):
        raise AiDraftError("AI returned JSON that is not an object.")
    return data


def _text(value: Any) -> str:
    """Строковое значение поля из ответа модели (всё остальное — пусто)."""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (int, float)):
        return str(value)
    return ""


class AiNoteParser:
    """
    Разбор сообщения (текст/ссылка/фото) в ``AiNoteDraft``.

    Системный промпт собирается из кастомных правил пользователя
    (``ai_prompt``), списка существующих источников и пользовательских
    колонок листа: модель сразу отвечает в нужной схеме.

    Три ступени каскада — ``AiProvider`` по порядку: Google AI Studio
    ➔ OpenRouter ➔ Cohere. Фото получает только Google AI Studio
    (``vision_models``). Каждый шаг — одна модель; при ошибке API
    (404/429/400/5xx, таймаут, сеть) или невалидном JSON для не-ссылки
    пишется предупреждение и берётся следующий шаг.
    """

    def __init__(
        self,
        client: AiClient,
        model: str,
        fallback_models: Sequence[str] = DEFAULT_FALLBACK_MODELS,
        vision_models: Sequence[str] = DEFAULT_VISION_MODELS,
        providers: Sequence[AiProvider] = (),
    ) -> None:
        """
        ``client``/``model`` — основная ступень (Google AI Studio).

        ``fallback_models`` пробуются, если настроенной модели нет или
        она ответила ошибкой. ``providers`` — резервы после неё в заданном
        порядке; по умолчанию без резервов (а фото они всё равно не берут).
        """
        primary = AiProvider(
            name=PROVIDER_GOOGLE,
            client=client,
            models=split_models(model, fallback_models),
            vision_models=tuple(vision_models),
        )
        self._providers: tuple[AiProvider, ...] = (primary, *providers)

    def providers(self, image: bytes | None = None) -> tuple[AiProvider, ...]:
        """
        Ступени каскада для этого сообщения: для фото — только Google.

        Тексты и ссылки идут по всем резервам: Google AI Studio ➔ OpenRouter
        ➔ Cohere. У резервов нет проверенных Vision-моделей, поэтому фото
        в них не отправляется вовсе.
        """
        if image is not None:
            return self._providers[:1]
        return self._providers

    def parse(
        self,
        text: str = "",
        image: bytes | None = None,
        file_id: str = "",
        sources: Sequence[str] = (),
        columns: Sequence[str] = (),
        ai_prompt: str = "",
    ) -> AiNoteDraft:
        """
        Черновик заметки из сообщения (текст, ссылка или фото).

        Первая удачная модель выигрывает; её имя уходит в
        ``draft.model_name`` (``"<провайдер>/<модель>"``). Если сработала
        только ссылка-заглушка (никто не вернул JSON), ``model_name``
        остаётся пустым — подпись «Model:» тогда не выводится.

        На весь перебор моделей даётся общий бюджет ``CASCADE_TIMEOUT``
        (``deadline``): оставшееся время урезает таймаут каждого запроса,
        а при его исчерпании перебор прерывается и возвращается последняя
        ошибка/ссылка-заглушка.
        """
        system = system_prompt(sources, columns, ai_prompt)
        user = self._content(text, image)
        problem: Exception | None = None
        deadline = time.monotonic() + CASCADE_TIMEOUT
        timed_out = False
        last_step = ""
        for provider in self.providers(image):
            for model in provider.steps(image):
                step = model_label(provider.name, model)
                last_step = step
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    logger.warning(
                        "AI cascade budget of %.0fs is exhausted before %s/%s",
                        CASCADE_TIMEOUT,
                        provider.name,
                        model,
                    )
                    logger.info(
                        "AI cascade step provider=%s model=%s elapsed_ms=0 "
                        "outcome=cascade_timeout",
                        provider.name,
                        model,
                    )
                    timed_out = True
                    break
                step_started = time.perf_counter()
                try:
                    raw = self._ask(
                        provider, model, system, user, min(MODEL_TIMEOUT, remaining)
                    )
                except Exception as error:
                    problem = error
                    if image is not None and is_vision_error(error):
                        elapsed_ms = int((time.perf_counter() - step_started) * 1000)
                        logger.info(
                            "AI cascade step provider=%s model=%s elapsed_ms=%d "
                            "outcome=vision_error",
                            provider.name,
                            model,
                            elapsed_ms,
                        )
                        # Не фото-модель: пробуем следующую модель Google.
                        logger.warning(
                            "AI provider %s model %s cannot read images: %s",
                            provider.name,
                            model,
                            error,
                        )
                        continue
                    if not _is_retryable(error):
                        elapsed_ms = int((time.perf_counter() - step_started) * 1000)
                        logger.info(
                            "AI cascade step provider=%s model=%s elapsed_ms=%d "
                            "outcome=error",
                            provider.name,
                            model,
                            elapsed_ms,
                        )
                        logger.info(
                            "AI cascade finished outcome=error final_step=%s",
                            step,
                        )
                        raise
                    elapsed_ms = int((time.perf_counter() - step_started) * 1000)
                    logger.info(
                        "AI cascade step provider=%s model=%s elapsed_ms=%d "
                        "outcome=retry",
                        provider.name,
                        model,
                        elapsed_ms,
                    )
                    logger.warning(
                        "AI provider %s model %s failed: %s",
                        provider.name,
                        model,
                        error,
                    )
                    continue
                try:
                    draft = self._draft_from(raw, file_id=file_id, wanted=columns)
                except AiDraftError as error:
                    problem = error
                    elapsed_ms = int((time.perf_counter() - step_started) * 1000)
                    logger.info(
                        "AI cascade step provider=%s model=%s elapsed_ms=%d "
                        "outcome=invalid_json",
                        provider.name,
                        model,
                        elapsed_ms,
                    )
                    if page_kind(text) != "link":
                        logger.warning(
                            "AI provider %s model %s returned no usable JSON: %r",
                            provider.name,
                            model,
                            (raw or "").strip()[:RAW_PREVIEW_LIMIT],
                        )
                        continue
                    logger.warning(
                        "AI provider %s model %s returned no usable JSON "
                        "for link %s: %r",
                        provider.name,
                        model,
                        text.strip(),
                        (raw or "").strip()[:RAW_PREVIEW_LIMIT],
                    )
                    logger.info(
                        "AI cascade finished outcome=link_fallback final_step=%s",
                        step,
                    )
                    return self._link_draft(text, file_id=file_id, wanted=columns)

                elapsed_ms = int((time.perf_counter() - step_started) * 1000)
                logger.info(
                    "AI cascade step provider=%s model=%s elapsed_ms=%d "
                    "outcome=success",
                    provider.name,
                    model,
                    elapsed_ms,
                )
                draft.model_name = model_label(provider.name, model)
                logger.info(
                    "AI cascade finished outcome=success final_step=%s",
                    draft.model_name,
                )
                return draft
            if timed_out:
                break
        if image is not None:
            # Фото: резервов нет, Google не справился — нужна Vision-модель.
            logger.info(
                "AI cascade finished outcome=vision_error final_step=%s",
                last_step or "none",
            )
            raise AiVisionError("All Google AI Studio models failed on the photo.")
        if problem is not None:
            logger.info(
                "AI cascade finished outcome=%s final_step=%s",
                "cascade_timeout" if timed_out else "exhausted",
                last_step or "none",
            )
            raise problem
        logger.info(
            "AI cascade finished outcome=link_fallback final_step=%s",
            last_step or "none",
        )
        return self._link_draft(text, file_id=file_id, wanted=columns)

    @staticmethod
    def _ask(
        provider: AiProvider,
        model: str,
        system: str,
        user: Any,
        timeout: float = MODEL_TIMEOUT,
    ) -> str:
        """
        Один запрос к модели провайдера; возвращает текст ответа.

        ``timeout`` ограничивает шаг оставшимся бюджетом каскада: зависший
        провайдер не съедает время остальных моделей.
        """
        response = provider.client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            temperature=0,
            timeout=timeout,
        )
        return response.choices[0].message.content or ""

    @staticmethod
    def _link_draft(
        text: str, file_id: str = "", wanted: Sequence[str] = ()
    ) -> AiNoteDraft:
        """
        Базовый черновик для ссылки: URL в колонку URL, сам URL — в title.

        Поле ``url`` ищется по имени колонки (без учёта регистра), поэтому
        работает и для переименованных шапок; фото (``file_id``) не теряется.
        """
        link = (text or "").strip()
        url_header = next(
            (name.strip() for name in wanted if name.strip().upper() == "URL"), ""
        )
        fields = {url_header: link} if url_header else {}
        return AiNoteDraft(title=link, fields=fields, screen=file_id)

    # --- сообщение для модели ---

    def _content(self, text: str, image: bytes | None) -> Any:
        """Части user-сообщения; для фото добавляется ``image_url`` data-URL."""
        parts = self._parts(text)
        if image is None:
            return parts
        encoded = base64.b64encode(image).decode("ascii")
        parts.append(
            {
                "type": "image_url",
                "image_url": {"url": f"data:image/jpeg;base64,{encoded}"},
            }
        )
        return parts

    @staticmethod
    def _parts(text: str) -> list[dict[str, Any]]:
        """
        Части user-сообщения: текст или ссылка (с заголовком и текстом страницы).

        Загрузка страницы идёт только для ссылки: текст и фото в сеть не ходят.
        """
        value = (text or "").strip()
        if page_kind(value) != "link":
            return [{"type": "text", "text": value or "Describe this screenshot."}]
        title, page = fetch_page(value)
        body = f"URL: {value}"
        if title or page:
            body += f"\nPage title: {title}\nPage text: {page}"
        return [{"type": "text", "text": body}]

    # --- ответ модели ---

    def _draft_from(
        self, raw: str, file_id: str = "", wanted: Sequence[str] = ()
    ) -> AiNoteDraft:
        """
        Строгий JSON ответа -> черновик.

        Поля берём из ``fields`` (так просит системный промпт); для обратной
        совместимости понимаем и старый ``extra_fields``, и плоские ключи
        вида ``{"PRICE": "10$"}``. В ``fields`` остаются только колонки,
        которые реально есть в шапке пользователя.
        """
        data = extract_json(raw)
        allowed = {name.strip().upper(): name.strip() for name in wanted}
        fields: dict[str, str] = {}
        for section in (data.get("fields"), data.get("extra_fields")):
            if isinstance(section, dict):
                fields.update(self._known_fields(section, allowed))
        flat = {key: value for key, value in data.items() if key not in _META_KEYS}
        fields.update(self._known_fields(flat, allowed))
        return AiNoteDraft(
            source=_text(data.get("source")),
            title=_text(data.get("title")),
            fields=fields,
            screen=file_id,
        )

    @staticmethod
    def _known_fields(
        values: dict[str, Any], allowed: dict[str, str]
    ) -> dict[str, str]:
        """Только заполненные колонки из шапки листа (без служебных)."""
        known: dict[str, str] = {}
        for name, value in values.items():
            header = allowed.get(str(name).strip().upper())
            text = _text(value)
            if header and text and header.upper() not in SERVICE_HEADERS:
                known[header] = text
        return known


def draft_fields(draft: AiNoteDraft) -> dict[str, str]:
    """
    Заполненные поля черновика «колонка -> значение» для записи в лист.

    Это всё, что модель вернула по шапке пользователя (``SUMMARY``, ``PRICE``,
    ``URL``, ...), плюс ``SCREEN`` с file_id фото. Служебные ``ID``,
    ``SOURCE``, ``TITLE``, ``STATUS`` и ``COMMENT`` пишутся отдельно (``create``).
    """
    fields: dict[str, str] = {
        name.strip(): value
        for name, value in draft.fields.items()
        if name.strip() and name.strip().upper() not in SERVICE_HEADERS
    }
    if draft.screen:
        fields["SCREEN"] = draft.screen
    return fields
