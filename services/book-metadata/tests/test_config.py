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


def test_metadata_services_default(monkeypatch) -> None:
    """Цепочка сервисов метаданных по умолчанию — openl, wiki, goob."""
    _set_env(monkeypatch)
    monkeypatch.delenv("METADATA_SERVICES", raising=False)
    settings = Settings(_env_file=None)
    assert settings.metadata_services == "openl,wiki,goob"
    assert settings.metadata_services_tuple == ("openl", "wiki", "goob")


def test_metadata_services_from_env(monkeypatch) -> None:
    """METADATA_SERVICES разбирается из строки через запятую в кортеж."""
    _set_env(monkeypatch)
    monkeypatch.setenv("METADATA_SERVICES", "openl")
    assert Settings(_env_file=None).metadata_services_tuple == ("openl",)

    monkeypatch.setenv("METADATA_SERVICES", "openl, wiki ,goob")
    assert Settings(_env_file=None).metadata_services_tuple == ("openl", "wiki", "goob")
