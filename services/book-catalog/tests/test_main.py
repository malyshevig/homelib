"""Тесты запуска: проверки внешних ресурсов, создание индекса и точка входа."""

import json

import pytest

import book_catalog.main as main_module
from book_catalog.config import Settings
from book_catalog.main import StartupError, _check_rabbitmq, handle_meta_ready_event, prepare


def _settings() -> Settings:
    """Минимальный валидный конфиг для тестов (без чтения .env)."""
    return Settings(
        opensearch_url="https://opensearch:9200",
        opensearch_user="homelib",
        opensearch_password="secret",
        rabbitmq_url="amqp://guest:guest@rabbit:5672/",
        _env_file=None,
    )


class _FakeIndices:
    """Фейк.indices OpenSearch: exists/create с настраиваемым поведением."""

    def __init__(self, owner):
        self._owner = owner

    def exists(self, index):
        if not self._owner._ping_ok:
            raise ConnectionError("opensearch down")
        return self._owner._exists

    def create(self, index, body):
        self._owner.created = {"index": index, "body": body}
        self._owner._exists = True


class _FakeOpenSearch:
    """Фейк sync-клиента OpenSearch."""

    def __init__(self, *, ping_ok: bool = True, exists: bool = False):
        self._ping_ok = ping_ok
        self._exists = exists
        self.created = None
        self.closed = False
        self.indices = _FakeIndices(self)

    def close(self):
        self.closed = True


class _Connection:
    """Фейк соединения RabbitMQ с настраиваемым флагом закрытия."""

    def __init__(self, closed: bool = False):
        self.is_closed = closed


def _patch(monkeypatch, client) -> None:
    """Ставит фейк OpenSearch-клиента для теста prepare."""
    monkeypatch.setattr(main_module, "_make_opensearch_client", lambda s: client)


def _patch_rabbit(monkeypatch, *, fail: bool = False) -> None:
    """Ставит фейк подключения к RabbitMQ."""

    async def connect(url):
        if fail:
            raise ConnectionError("rabbit down")
        return _Connection()

    monkeypatch.setattr(main_module.aio_pika, "connect_robust", connect)


# --- health-проверка RabbitMQ -----------------------------------------------


@pytest.mark.asyncio
async def test_check_rabbitmq_async() -> None:
    assert await _check_rabbitmq(_Connection(closed=False)) is True
    assert await _check_rabbitmq(_Connection(closed=True)) is False


# --- prepare ----------------------------------------------------------------


@pytest.mark.asyncio
async def test_prepare_raises_when_opensearch_unavailable(monkeypatch) -> None:
    """Недоступный OpenSearch при старте — понятная StartupError."""
    client = _FakeOpenSearch(ping_ok=False)
    _patch(monkeypatch, client)
    _patch_rabbit(monkeypatch)

    with pytest.raises(StartupError, match="OpenSearch"):
        await prepare(_settings())
    assert client.closed  # клиент закрыт при ошибке


@pytest.mark.asyncio
async def test_prepare_raises_when_rabbitmq_unavailable(monkeypatch) -> None:
    """Недоступный RabbitMQ при старте — понятная StartupError."""
    client = _FakeOpenSearch(ping_ok=True)
    _patch(monkeypatch, client)
    _patch_rabbit(monkeypatch, fail=True)

    with pytest.raises(StartupError, match="RabbitMQ"):
        await prepare(_settings())
    assert client.closed


@pytest.mark.asyncio
async def test_prepare_creates_index_when_missing(monkeypatch) -> None:
    """Индекса нет при старте — prepare создаёт его идемпотентно."""
    client = _FakeOpenSearch(ping_ok=True, exists=False)
    _patch(monkeypatch, client)
    _patch_rabbit(monkeypatch)

    connection, store = await prepare(_settings())

    assert connection is not None
    assert client.created is not None
    assert client.created["index"] == "homelib"
    assert store is not None


@pytest.mark.asyncio
async def test_prepare_succeeds_when_all_resources_up(monkeypatch) -> None:
    """Все ресурсы доступны и индекс есть — prepare успешен, индекс не пересоздаётся."""
    client = _FakeOpenSearch(ping_ok=True, exists=True)
    _patch(monkeypatch, client)
    _patch_rabbit(monkeypatch)

    connection, store = await prepare(_settings())

    assert connection is not None
    assert client.created is None  # индекс уже был — создание не повторялось


# --- handle_meta_ready_event ------------------------------------------------


class _FakeStore:
    """Фейковое хранилище OpenSearch: записывает проиндексированные документы."""

    def __init__(self):
        self.indexed: list[dict] = []

    async def index_book(self, document):
        self.indexed.append(document)


@pytest.mark.asyncio
async def test_handle_meta_ready_event_indexes_book() -> None:
    """Обработчик разбирает событие и индексирует документ в OpenSearch."""
    store = _FakeStore()
    body = json.dumps(
        {
            "sha256": "a" * 64,
            "isbn": "9780306406157",
            "title": "Book",
            "authors": ["Author"],
            "publisher": "Publisher",
            "year": "2020",
            "markdown_s3_key": "markdown/a.md",
        }
    ).encode()

    await handle_meta_ready_event(body, store=store)

    assert len(store.indexed) == 1
    doc = store.indexed[0]
    assert doc["sha256"] == "a" * 64
    assert doc["publisher"] == "Publisher"
    assert doc["year"] == "2020"


# --- main: точка входа ------------------------------------------------------


def test_main_exits_on_startup_error(monkeypatch) -> None:
    """main завершается с кодом 1 при недоступном ресурсе."""

    async def fail_run(settings):
        raise StartupError("ресурс недоступен")

    monkeypatch.setattr(main_module, "run", fail_run)
    monkeypatch.setattr(main_module, "Settings", _settings)

    with pytest.raises(SystemExit) as exc_info:
        main_module.main()
    assert exc_info.value.code == 1
