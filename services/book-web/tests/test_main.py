"""Тесты запуска: проверки внешних ресурсов при старте и точка входа."""

import pytest

import book_web.main as main_module
from book_web.config import Settings
from book_web.main import StartupError, prepare


def _settings() -> Settings:
    """Минимальный валидный конфиг для тестов (без чтения .env)."""
    return Settings(
        opensearch_url="https://opensearch:9200",
        opensearch_user="homelib",
        opensearch_password="secret",
        book_metadata_database_url="postgresql+asyncpg://u:p@localhost:5432/book_metadata",
        book_cards_url="http://book-cards:8081",
        s3_endpoint_url="http://minio:9000",
        s3_bucket="homelib",
        s3_access_key="key",
        s3_secret_key="secret",
        rabbitmq_url="amqp://guest:guest@localhost:5672/",
        _env_file=None,
    )


class FakeOpenSearchClient:
    """Фейк OpenSearch-клиента: ping настраивается."""

    def __init__(self, ping_ok: bool = True):
        self._ping_ok = ping_ok
        self.closed = False

    def ping(self):
        return self._ping_ok

    def close(self):
        self.closed = True


class FakeS3:
    """Фейк S3-клиента: head_bucket либо успех, либо ошибка."""

    def __init__(self, ok: bool = True):
        self._ok = ok

    def head_bucket(self, Bucket):
        if not self._ok:
            raise RuntimeError("bucket unavailable")
        return {}


class FakeChannel:
    """Фейк канала RabbitMQ."""

    async def close(self):
        pass


class FakeRabbitConnection:
    """Фейк соединения RabbitMQ."""

    async def channel(self):
        return FakeChannel()

    async def close(self):
        pass


def _patch(monkeypatch, *, os_ok: bool = True, s3_ok: bool = True, rabbit_ok: bool = True) -> None:
    """Ставит фейки OpenSearch, S3 и RabbitMQ для теста prepare."""
    monkeypatch.setattr(main_module, "_make_opensearch_client", lambda s: FakeOpenSearchClient(os_ok))
    monkeypatch.setattr(main_module, "_make_s3_client", lambda s: FakeS3(s3_ok))

    async def fake_connect(url):
        if not rabbit_ok:
            raise ConnectionError("rabbit down")
        return FakeRabbitConnection()

    monkeypatch.setattr(main_module.aio_pika, "connect_robust", fake_connect)


@pytest.mark.asyncio
async def test_prepare_raises_when_opensearch_unavailable(monkeypatch) -> None:
    """Недоступный OpenSearch при старте — понятная StartupError."""
    _patch(monkeypatch, os_ok=False)
    with pytest.raises(StartupError, match="OpenSearch"):
        await prepare(_settings())


@pytest.mark.asyncio
async def test_prepare_raises_when_s3_unavailable(monkeypatch) -> None:
    """Недоступный бакет S3 при старте — понятная StartupError."""
    _patch(monkeypatch, os_ok=True, s3_ok=False)
    with pytest.raises(StartupError, match="Бакет S3"):
        await prepare(_settings())


@pytest.mark.asyncio
async def test_prepare_raises_when_rabbit_unavailable(monkeypatch) -> None:
    """Недоступный RabbitMQ при старте — понятная StartupError."""
    _patch(monkeypatch, os_ok=True, s3_ok=True, rabbit_ok=False)
    with pytest.raises(StartupError, match="RabbitMQ"):
        await prepare(_settings())


@pytest.mark.asyncio
async def test_prepare_succeeds_when_resources_up(monkeypatch) -> None:
    """OpenSearch, S3 и RabbitMQ доступны — prepare возвращает приложение и cleanup."""
    _patch(monkeypatch, os_ok=True, s3_ok=True, rabbit_ok=True)

    app, cleanup = await prepare(_settings())

    assert app is not None
    assert callable(cleanup)


def test_main_exits_on_startup_error(monkeypatch) -> None:
    """main завершается с кодом 1 при недоступном ресурсе."""

    async def fail_run(settings):
        raise StartupError("ресурс недоступен")

    monkeypatch.setattr(main_module, "run", fail_run)
    monkeypatch.setattr(main_module, "Settings", _settings)

    with pytest.raises(SystemExit) as exc_info:
        main_module.main()
    assert exc_info.value.code == 1
