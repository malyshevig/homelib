"""Тесты инициализации внешних ресурсов: создание и отказ при сбое."""

from unittest.mock import AsyncMock, MagicMock

import aio_pika
import pytest
from botocore.exceptions import ClientError

import telegram_book_ingest.bootstrap as bootstrap
from telegram_book_ingest.config import Settings

NOT_FOUND = ClientError({"Error": {"Code": "404", "Message": "Not Found"}}, "HeadBucket")


@pytest.fixture
def settings() -> Settings:
    """Конфиг без обращения к переменным окружения."""
    return Settings(
        telegram_api_id=1,
        telegram_api_hash="hash",
        telegram_session="session",
        telegram_folder="books",
        database_url="postgresql+asyncpg://db:5432/homelib",
        s3_endpoint_url="http://minio:9000",
        s3_bucket="books",
        s3_access_key="key",
        s3_secret_key="secret",
        rabbitmq_url="amqp://rabbit:5672/",
        book_cards_url="http://book-cards:8081",
        max_file_size_mb=100,
    )


class _FakeConnection:
    """Фейк соединения PostgreSQL: либо успех, либо ошибка на входе."""

    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.executed: list = []

    async def __aenter__(self):
        if self.fail:
            raise OSError("connection refused")
        return self

    async def __aexit__(self, *exc) -> bool:
        return False

    async def execute(self, statement) -> None:
        self.executed.append(statement)


class _FakeEngine:
    """Фейк async-движка SQLAlchemy."""

    def __init__(self, connection: _FakeConnection) -> None:
        self._connection = connection
        self.disposed = False

    def connect(self) -> _FakeConnection:
        return self._connection

    async def dispose(self) -> None:
        self.disposed = True


@pytest.mark.asyncio
async def test_check_database_ok(monkeypatch, settings) -> None:
    """Успешное подключение: выполняется SELECT 1 и движок закрывается."""
    connection = _FakeConnection()
    engine = _FakeEngine(connection)
    monkeypatch.setattr(bootstrap, "create_async_engine", lambda url: engine)

    await bootstrap.check_database(settings)

    assert len(connection.executed) == 1
    assert engine.disposed is True


@pytest.mark.asyncio
async def test_check_database_refuses_when_unavailable(monkeypatch, settings) -> None:
    """Недоступная БД: ошибка пробрасывается, движок закрывается."""
    engine = _FakeEngine(_FakeConnection(fail=True))
    monkeypatch.setattr(bootstrap, "create_async_engine", lambda url: engine)

    with pytest.raises(OSError):
        await bootstrap.check_database(settings)

    assert engine.disposed is True


def test_ensure_bucket_creates_when_missing(monkeypatch, settings) -> None:
    """Бакета нет: head_bucket падает с 404, затем вызывается create_bucket."""
    client = MagicMock()
    client.head_bucket.side_effect = NOT_FOUND
    boto3_mock = MagicMock()
    boto3_mock.client.return_value = client
    monkeypatch.setattr(bootstrap, "boto3", boto3_mock)

    bootstrap.ensure_bucket(settings)

    client.create_bucket.assert_called_once_with(Bucket="books")


def test_ensure_bucket_reuses_existing(monkeypatch, settings) -> None:
    """Бакет уже есть: create_bucket не вызывается."""
    client = MagicMock()
    boto3_mock = MagicMock()
    boto3_mock.client.return_value = client
    monkeypatch.setattr(bootstrap, "boto3", boto3_mock)

    bootstrap.ensure_bucket(settings)

    client.head_bucket.assert_called_once_with(Bucket="books")
    client.create_bucket.assert_not_called()


def test_ensure_bucket_refuses_when_storage_down(monkeypatch, settings) -> None:
    """Хранилище недоступно: ошибка создания бакета пробрасывается."""
    client = MagicMock()
    client.head_bucket.side_effect = NOT_FOUND
    client.create_bucket.side_effect = OSError("storage unreachable")
    boto3_mock = MagicMock()
    boto3_mock.client.return_value = client
    monkeypatch.setattr(bootstrap, "boto3", boto3_mock)

    with pytest.raises(OSError):
        bootstrap.ensure_bucket(settings)


@pytest.mark.asyncio
async def test_ensure_exchange_declares_durable(monkeypatch, settings) -> None:
    """Exchange объявляется как durable topic, соединение закрывается."""
    channel = AsyncMock()
    connection = AsyncMock()
    connection.channel.return_value = channel
    aio_pika_mock = MagicMock()
    aio_pika_mock.connect_robust = AsyncMock(return_value=connection)
    aio_pika_mock.ExchangeType = aio_pika.ExchangeType
    monkeypatch.setattr(bootstrap, "aio_pika", aio_pika_mock)

    await bootstrap.ensure_exchange(settings)

    channel.declare_exchange.assert_awaited_once_with(
        "homelib.ingest", aio_pika.ExchangeType.TOPIC, durable=True
    )
    connection.close.assert_awaited_once()


@pytest.mark.asyncio
async def test_ensure_exchange_refuses_when_broker_down(monkeypatch, settings) -> None:
    """Брокер недоступен: ошибка подключения пробрасывается."""
    aio_pika_mock = MagicMock()
    aio_pika_mock.connect_robust = AsyncMock(side_effect=OSError("broker down"))
    monkeypatch.setattr(bootstrap, "aio_pika", aio_pika_mock)

    with pytest.raises(OSError):
        await bootstrap.ensure_exchange(settings)


@pytest.mark.asyncio
async def test_initialize_runs_all_steps(monkeypatch, settings) -> None:
    """initialize вызывает все три шага подготовки ресурсов."""
    calls = []
    monkeypatch.setattr(
        bootstrap, "check_database", AsyncMock(side_effect=lambda s: calls.append("db"))
    )
    monkeypatch.setattr(
        bootstrap, "ensure_bucket", MagicMock(side_effect=lambda s: calls.append("s3"))
    )
    monkeypatch.setattr(
        bootstrap, "ensure_exchange", AsyncMock(side_effect=lambda s: calls.append("mq"))
    )

    await bootstrap.initialize(settings)

    assert calls == ["db", "s3", "mq"]