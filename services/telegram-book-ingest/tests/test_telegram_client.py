"""Тест адаптера Telethon: невалидная сессия даёт понятную ошибку."""

import pytest

from telegram_book_ingest.config import Settings
from telegram_book_ingest.telegram_client import create_client


def _settings(session: str) -> Settings:
    """Минимальный валидный конфиг с заданной строкой сессии."""
    return Settings(
        telegram_api_id=1,
        telegram_api_hash="hash",
        telegram_session=session,
        telegram_folder="books",
        database_url="postgresql+asyncpg://db:5432/homelib",
        s3_endpoint_url="http://minio:9000",
        s3_bucket="books",
        s3_access_key="key",
        s3_secret_key="secret",
        rabbitmq_url="amqp://rabbit:5672/",
        max_file_size_mb=100,
    )


def test_create_client_rejects_invalid_session() -> None:
    """Невалидная строка сессии пробрасывает ValueError, а не падает тихо."""
    with pytest.raises(ValueError):
        create_client(_settings("not-a-valid-session"))