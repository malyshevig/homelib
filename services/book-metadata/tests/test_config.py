"""Тесты конфигурации: загрузка из окружения и отказ при отсутствии полей."""

import pytest
from pydantic import ValidationError

from book_metadata.config import Settings

# Полный набор обязательных переменных для успешной загрузки
_FULL_ENV = {
    "RABBITMQ_URL": "amqp://user:pass@localhost:5672/",
    "S3_ENDPOINT_URL": "http://localhost:9000",
    "S3_BUCKET": "homelib",
    "S3_ACCESS_KEY": "key",
    "S3_SECRET_KEY": "secret",
    "DATABASE_URL": "postgresql+asyncpg://user:pass@localhost:5432/db",
    "BOOK_CARDS_URL": "http://book-cards:8081",
    "METADATA_SERVICE_URL": "http://host.docker.internal:8025",
}


def _set_env(monkeypatch, env=_FULL_ENV):
    """Выставляет полный набор переменных окружения через monkeypatch."""
    for name, value in env.items():
        monkeypatch.setenv(name, value)


def test_settings_loads_from_env(monkeypatch) -> None:
    """Настройки загружаются из переменных окружения; дефолты применены."""
    _set_env(monkeypatch)
    settings = Settings(_env_file=None)
    assert settings.rabbitmq_url == "amqp://user:pass@localhost:5672/"
    assert settings.database_url.startswith("postgresql+asyncpg://")
    # Значения по умолчанию
    assert settings.rabbitmq_exchange == "homelib.ingest"
    assert settings.health_port == 8083
    assert settings.max_attempts == 5
    assert settings.log_level == "INFO"
    # Дефолты трассировки
    assert settings.tracing_endpoint == "http://localhost:4318/v1/traces"
    assert settings.tracing_enabled is True


def test_tracing_settings_from_env(monkeypatch) -> None:
    """TRACING_ENDPOINT и TRACING_ENABLED читаются из переменных окружения."""
    _set_env(monkeypatch)
    monkeypatch.setenv("TRACING_ENDPOINT", "http://jaeger:4318/v1/traces")
    monkeypatch.setenv("TRACING_ENABLED", "false")

    settings = Settings(_env_file=None)

    assert settings.tracing_endpoint == "http://jaeger:4318/v1/traces"
    assert settings.tracing_enabled is False


@pytest.mark.parametrize("missing", sorted(_FULL_ENV))
def test_settings_fails_without_required(monkeypatch, missing) -> None:
    """Отсутствие любого обязательного поля — ошибка валидации."""
    _set_env(monkeypatch)
    monkeypatch.delenv(missing)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_metadata_service_url_from_env(monkeypatch) -> None:
    """METADATA_SERVICE_URL читается из переменной окружения."""
    _set_env(monkeypatch)
    monkeypatch.setenv("METADATA_SERVICE_URL", "http://metadata:8025")
    assert Settings(_env_file=None).metadata_service_url == "http://metadata:8025"


def test_metadata_service_timeout_default(monkeypatch) -> None:
    """Таймаут REST-сервиса метаданных по умолчанию — 120 секунд."""
    _set_env(monkeypatch)
    monkeypatch.delenv("METADATA_SERVICE_TIMEOUT", raising=False)
    assert Settings(_env_file=None).metadata_service_timeout == 120.0


def test_metadata_service_timeout_from_env(monkeypatch) -> None:
    """METADATA_SERVICE_TIMEOUT читается из переменной окружения."""
    _set_env(monkeypatch)
    monkeypatch.setenv("METADATA_SERVICE_TIMEOUT", "30")
    assert Settings(_env_file=None).metadata_service_timeout == 30.0
