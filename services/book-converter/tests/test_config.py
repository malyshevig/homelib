"""Юнит-тесты конфигурации book-converter: валидный конфиг и отказы."""

import pytest
from pydantic import ValidationError

from book_converter.config import Settings

# Полный набор переменных окружения для валидного конфига
VALID_ENV = {
    "RABBITMQ_URL": "amqp://guest:guest@rabbit:5672/",
    "S3_ENDPOINT_URL": "http://minio:9000",
    "S3_BUCKET": "books",
    "S3_ACCESS_KEY": "minioadmin",
    "S3_SECRET_KEY": "minioadmin",
}


def _apply_env(monkeypatch, **overrides: str) -> None:
    """Выставляет переменные окружения для теста."""
    for key, value in {**VALID_ENV, **overrides}.items():
        monkeypatch.setenv(key, value)


def test_valid_config_with_defaults(monkeypatch) -> None:
    """Полный набор переменных даёт валидный конфиг с дефолтами."""
    _apply_env(monkeypatch)

    settings = Settings(_env_file=None)

    assert settings.rabbitmq_exchange == "homelib.ingest"
    assert settings.health_port == 8082
    assert settings.max_attempts == 5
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


def test_missing_rabbitmq_url_rejected(monkeypatch) -> None:
    """Отсутствие RABBITMQ_URL — отказ при создании настроек."""
    _apply_env(monkeypatch)
    monkeypatch.delenv("RABBITMQ_URL")

    with pytest.raises(ValidationError, match="rabbitmq_url"):
        Settings(_env_file=None)


def test_missing_s3_settings_rejected(monkeypatch) -> None:
    """Отсутствие учётных данных S3 — отказ при создании настроек."""
    _apply_env(monkeypatch)
    monkeypatch.delenv("S3_SECRET_KEY")

    with pytest.raises(ValidationError, match="s3_secret_key"):
        Settings(_env_file=None)