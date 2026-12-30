"""Юнит-тесты конфигурации: валидный конфиг и оба отказа."""

import pytest
from pydantic import ValidationError

from telegram_book_ingest.config import Settings

# Полный набор переменных окружения для валидного конфига
VALID_ENV = {
    "TELEGRAM_API_ID": "123456",
    "TELEGRAM_API_HASH": "0123456789abcdef0123456789abcdef",
    "TELEGRAM_SESSION": "1BVtsom4example",
    "TELEGRAM_FOLDER": "books",
    "DATABASE_URL": "postgresql+asyncpg://homelib:secret@db:5432/homelib",
    "S3_ENDPOINT_URL": "http://minio:9000",
    "S3_BUCKET": "books",
    "S3_ACCESS_KEY": "minioadmin",
    "S3_SECRET_KEY": "minioadmin",
    "RABBITMQ_URL": "amqp://guest:guest@rabbit:5672/",
    "BOOK_CARDS_URL": "http://book-cards:8081",
    "MAX_FILE_SIZE_MB": "2048",
}


def _apply_env(monkeypatch, **overrides: str) -> None:
    """Выставляет переменные окружения для теста."""
    for key, value in {**VALID_ENV, **overrides}.items():
        monkeypatch.setenv(key, value)


def test_valid_config(monkeypatch) -> None:
    """Полный набор переменных даёт валидный конфиг с дефолтами."""
    _apply_env(monkeypatch)

    settings = Settings(_env_file=None)

    assert settings.telegram_folder == "books"
    assert settings.max_file_size_mb == 2048
    assert settings.book_cards_url == "http://book-cards:8081"
    # Значения по умолчанию из design.md
    assert settings.folder_refresh_seconds == 300
    assert settings.rabbitmq_exchange == "homelib.ingest"
    assert settings.log_level == "INFO"
    # Дефолты трассировки
    assert settings.tracing_endpoint == "http://localhost:4318/v1/traces"
    assert settings.tracing_enabled is True


def test_tracing_settings_from_env(monkeypatch) -> None:
    """TRACING_ENDPOINT и TRACING_ENABLED читаются из переменных окружения."""
    _apply_env(
        monkeypatch,
        TRACING_ENDPOINT="http://jaeger:4318/v1/traces",
        TRACING_ENABLED="false",
    )

    settings = Settings(_env_file=None)

    assert settings.tracing_endpoint == "http://jaeger:4318/v1/traces"
    assert settings.tracing_enabled is False


def test_empty_folder_rejected(monkeypatch) -> None:
    """Пустой TELEGRAM_FOLDER — отказ при создании настроек."""
    _apply_env(monkeypatch, TELEGRAM_FOLDER="   ")

    with pytest.raises(ValidationError, match="TELEGRAM_FOLDER"):
        Settings(_env_file=None)


def test_missing_session_rejected(monkeypatch) -> None:
    """Отсутствие TELEGRAM_SESSION — отказ при создании настроек."""
    _apply_env(monkeypatch)
    monkeypatch.delenv("TELEGRAM_SESSION")

    with pytest.raises(ValidationError, match="telegram_session"):
        Settings(_env_file=None)