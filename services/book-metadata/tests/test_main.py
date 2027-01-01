"""Тесты запуска: проверки внешних ресурсов при старте и в readiness."""

import json
from datetime import datetime, timezone

import pytest

import book_metadata.main as main_module
from book_metadata.config import Settings
from book_metadata.main import (
    StartupError,
    _check_database,
    _check_rabbitmq,
    _check_s3,
    prepare,
)
from book_metadata.models import BookMetadata

pytestmark = pytest.mark.asyncio


def _settings() -> Settings:
    """Минимальный валидный конфиг для тестов (без чтения .env)."""
    return Settings(
        rabbitmq_url="amqp://guest:guest@rabbit:5672/",
        s3_endpoint_url="http://minio:9000",
        s3_bucket="books",
        s3_access_key="key",
        s3_secret_key="secret",
        database_url="postgresql+asyncpg://user:pass@db:5432/meta",
        book_cards_url="http://book-cards:8081",
        metadata_service_url="http://host.docker.internal:8025",
        _env_file=None,
    )


class _S3Client:
    """Фейк S3-клиента: head_bucket либо успех, либо ошибка."""

    def __init__(self, fail: bool = False):
        self.fail = fail

    def head_bucket(self, Bucket):
        if self.fail:
            raise RuntimeError("bucket unavailable")
        return {}


class _Connection:
    """Фейк соединения RabbitMQ с настраиваемым флагом закрытия."""

    def __init__(self, closed: bool = False):
        self.is_closed = closed


class _FakeInspector:
    """Фейк инспектора SQLAlchemy: отдаёт заданный список таблиц."""

    def __init__(self, tables):
        self._tables = tables

    def get_table_names(self):
        return self._tables


class _FakeConn:
    """Фейк соединения БД: поддерживает execute и run_sync."""

    def __init__(self, engine):
        self._engine = engine

    async def __aenter__(self):
        if self._engine._connect_fail:
            raise ConnectionError("db down")
        return self

    async def __aexit__(self, *args):
        return False

    async def execute(self, stmt):
        return None

    async def run_sync(self, fn):
        return fn(None)


class _FakeEngine:
    """Фейк движка БД с настраиваемым поведением соединения."""

    def __init__(self, tables=None, connect_fail: bool = False):
        self._tables = tables if tables is not None else ["book_metadata"]
        self._connect_fail = connect_fail
        self.disposed = False

    def connect(self):
        return _FakeConn(self)

    async def dispose(self):
        self.disposed = True


def _patch_prepare_deps(monkeypatch, engine) -> None:
    """Ставит фейки S3/RabbitMQ/БД для теста prepare."""
    monkeypatch.setattr(main_module, "_make_s3_client", lambda s: _S3Client())

    async def ok_connect(url):
        return _Connection()

    monkeypatch.setattr(main_module.aio_pika, "connect_robust", ok_connect)
    monkeypatch.setattr(main_module.db, "create_engine", lambda url: engine)


# --- health-проверки -------------------------------------------------------


async def test_check_s3_true_when_bucket_exists() -> None:
    assert await _check_s3(_S3Client(), "books") is True


async def test_check_s3_false_when_unavailable() -> None:
    assert await _check_s3(_S3Client(fail=True), "books") is False


async def test_check_rabbitmq_true_when_open() -> None:
    assert await _check_rabbitmq(_Connection(closed=False)) is True


async def test_check_rabbitmq_false_when_closed() -> None:
    assert await _check_rabbitmq(_Connection(closed=True)) is False


async def test_check_database_true_when_connects() -> None:
    assert await _check_database(_FakeEngine()) is True


async def test_check_database_false_when_unavailable() -> None:
    assert await _check_database(_FakeEngine(connect_fail=True)) is False


# --- prepare: проверки ресурсов и миграций ---------------------------------


async def test_prepare_raises_when_s3_unavailable(monkeypatch) -> None:
    """Недоступный бакет S3 при старте — понятная StartupError."""
    monkeypatch.setattr(
        main_module, "_make_s3_client", lambda s: _S3Client(fail=True)
    )
    with pytest.raises(StartupError, match="Бакет S3"):
        await prepare(_settings())


async def test_prepare_raises_when_rabbitmq_unavailable(monkeypatch) -> None:
    """Недоступный RabbitMQ при старте — понятная StartupError."""
    monkeypatch.setattr(main_module, "_make_s3_client", lambda s: _S3Client())

    async def fail_connect(url):
        raise ConnectionError("rabbit down")

    monkeypatch.setattr(main_module.aio_pika, "connect_robust", fail_connect)
    with pytest.raises(StartupError, match="RabbitMQ"):
        await prepare(_settings())


async def test_prepare_raises_when_postgres_unavailable(monkeypatch) -> None:
    """Недоступный PostgreSQL при старте — понятная StartupError."""
    _patch_prepare_deps(monkeypatch, _FakeEngine(connect_fail=True))
    with pytest.raises(StartupError, match="PostgreSQL"):
        await prepare(_settings())


async def test_prepare_raises_when_migrations_not_applied(monkeypatch) -> None:
    """Неприменённые миграции — StartupError с указанием команды."""
    _patch_prepare_deps(monkeypatch, _FakeEngine(tables=["other_table"]))
    monkeypatch.setattr(
        main_module, "inspect", lambda conn: _FakeInspector(["other_table"])
    )
    with pytest.raises(StartupError, match="Миграции"):
        await prepare(_settings())


async def test_prepare_succeeds_when_all_resources_up(monkeypatch) -> None:
    """Все ресурсы доступны и миграции применены — prepare успешен."""
    _patch_prepare_deps(
        monkeypatch, _FakeEngine(tables=["book_metadata"])
    )
    monkeypatch.setattr(
        main_module, "inspect", lambda conn: _FakeInspector(["book_metadata"])
    )
    connection, s3_client, engine = await prepare(_settings())
    assert connection is not None
    assert isinstance(engine, _FakeEngine)


# --- handle_converted_event: публикация book.meta_ready --------------------


class _FakeSession:
    """Фейк сессии: фиксирует commit."""

    def __init__(self):
        self.committed = False

    async def commit(self):
        self.committed = True


class _FakeSessionCtx:
    """Асинхронный контекст-менеджер сессии."""

    def __init__(self, session):
        self._session = session

    async def __aenter__(self):
        return self._session

    async def __aexit__(self, *args):
        return False


class _FakeSessionmaker:
    """sessionmaker: возвращает контекст сессии."""

    def __init__(self):
        self.session = _FakeSession()

    def __call__(self):
        return _FakeSessionCtx(self.session)


class _FakePublisher:
    """Фейк паблишера: фиксирует опубликованные события book.meta_ready."""

    def __init__(self):
        self.published = []

    async def publish_meta_ready(self, event):
        self.published.append(event)


def _metadata() -> BookMetadata:
    now = datetime(2026, 12, 27, tzinfo=timezone.utc)
    return BookMetadata(
        sha256="a" * 64,
        isbn="9780306406157",
        markdown_key="markdown/x.md",
        title="Book",
        authors=["A"],
        publisher="Publisher",
        year="2020",
        source="openl",
        fetched_at=now,
        created_at=now,
    )


_BODY = json.dumps(
    {"sha256": "a" * 64, "markdown_s3_key": "markdown/x.md"}
).encode()


async def test_handle_converted_event_publishes_on_success(monkeypatch) -> None:
    """При успехе: book.meta_ready опубликован, метаданные возвращены."""
    metadata = _metadata()

    async def fake_process_event(event, *, session, storage, cards_client=None, metadata_client=None, max_attempts):
        return metadata

    monkeypatch.setattr(main_module.pipeline, "process_event", fake_process_event)
    publisher = _FakePublisher()

    result = await main_module.handle_converted_event(
        _BODY,
        sessionmaker=_FakeSessionmaker(),
        storage=None,
        publisher=publisher,
        metadata_client=None,
        max_attempts=3,
    )

    assert result is metadata
    assert len(publisher.published) == 1
    assert publisher.published[0].isbn == "9780306406157"
    assert publisher.published[0].sha256 == "a" * 64
    assert publisher.published[0].publisher == "Publisher"
    assert publisher.published[0].year == "2020"


async def test_handle_converted_event_publishes_filename_and_description(
    monkeypatch,
) -> None:
    """meta_ready содержит filename и description (caption) из события."""
    metadata = _metadata()

    async def fake_process_event(event, *, session, storage, cards_client=None, metadata_client=None, max_attempts):
        return metadata

    monkeypatch.setattr(main_module.pipeline, "process_event", fake_process_event)
    publisher = _FakePublisher()
    body = json.dumps(
        {
            "sha256": "a" * 64,
            "markdown_s3_key": "markdown/x.md",
            "caption": "Название из Telegram",
            "filename": "book.pdf",
        }
    ).encode()

    await main_module.handle_converted_event(
        body,
        sessionmaker=_FakeSessionmaker(),
        storage=None,
        publisher=publisher,
        metadata_client=None,
        max_attempts=3,
    )

    published = publisher.published[0]
    assert published.filename == "book.pdf"
    assert published.description == "Название из Telegram"


async def test_handle_converted_event_publishes_placeholder_with_null_isbn(
    monkeypatch,
) -> None:
    """Карточка без библиографии: book.meta_ready публикуется с isbn=null."""
    now = datetime(2026, 12, 31, tzinfo=timezone.utc)
    placeholder = BookMetadata(
        sha256="a" * 64,
        isbn=None,
        markdown_key="markdown/x.md",
        title="Книга без ISBN",
        source="telegram",
        fetched_at=now,
        created_at=now,
    )

    async def fake_process_event(event, *, session, storage, cards_client=None, metadata_client=None, max_attempts):
        return placeholder

    monkeypatch.setattr(main_module.pipeline, "process_event", fake_process_event)
    publisher = _FakePublisher()

    result = await main_module.handle_converted_event(
        _BODY,
        sessionmaker=_FakeSessionmaker(),
        storage=None,
        publisher=publisher,
        metadata_client=None,
        max_attempts=3,
    )

    assert result is placeholder
    assert len(publisher.published) == 1
    assert publisher.published[0].isbn is None
    assert publisher.published[0].source == "telegram"
    assert json.loads(publisher.published[0].to_json())["isbn"] is None


async def test_handle_converted_event_no_publish_on_skip(monkeypatch) -> None:
    """При пропуске (None): событие не публикуется."""

    async def fake_process_event(event, *, session, storage, cards_client=None, metadata_client=None, max_attempts):
        return None

    monkeypatch.setattr(main_module.pipeline, "process_event", fake_process_event)
    publisher = _FakePublisher()

    result = await main_module.handle_converted_event(
        _BODY,
        sessionmaker=_FakeSessionmaker(),
        storage=None,
        publisher=publisher,
        metadata_client=None,
        max_attempts=3,
    )

    assert result is None
    assert publisher.published == []
