"""Тесты запуска: проверки внешних ресурсов при старте и в readiness."""

import pytest

import book_converter.main as main_module
from book_converter.config import Settings
from book_converter.main import StartupError, _check_rabbitmq, _check_s3, prepare

pytestmark = pytest.mark.asyncio


def _settings() -> Settings:
    """Минимальный валидный конфиг для тестов."""
    return Settings(
        rabbitmq_url="amqp://guest:guest@rabbit:5672/",
        s3_endpoint_url="http://minio:9000",
        s3_bucket="books",
        s3_access_key="key",
        s3_secret_key="secret",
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


async def test_check_s3_true_when_bucket_exists() -> None:
    """S3 доступен: head_bucket проходит — True."""
    assert await _check_s3(_S3Client(), "books") is True


async def test_check_s3_false_when_unavailable() -> None:
    """S3 недоступен: ошибка head_bucket — False."""
    assert await _check_s3(_S3Client(fail=True), "books") is False


async def test_check_rabbitmq_true_when_open() -> None:
    """Открытое соединение RabbitMQ — True."""
    assert await _check_rabbitmq(_Connection(closed=False)) is True


async def test_check_rabbitmq_false_when_closed() -> None:
    """Закрытое соединение RabbitMQ — False."""
    assert await _check_rabbitmq(_Connection(closed=True)) is False


async def test_prepare_raises_when_s3_unavailable(monkeypatch) -> None:
    """Недоступный бакет S3 при старте — понятная StartupError."""
    monkeypatch.setattr(main_module, "_make_s3_client", lambda settings: _S3Client(fail=True))

    with pytest.raises(StartupError, match="Бакет S3"):
        await prepare(_settings())