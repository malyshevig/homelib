"""Тесты конфигурации: загрузка из окружения и отказ при отсутствии полей."""

import pytest
from pydantic import ValidationError

from book_catalog.config import Settings

# Полный набор обязательных переменных для успешной загрузки
_FULL_ENV = {
    "OPENSEARCH_URL": "https://localhost:9200",
    "OPENSEARCH_USER": "homelib",
    "OPENSEARCH_PASSWORD": "secret",
    "RABBITMQ_URL": "amqp://user:pass@localhost:5672/",
}


def _set_env(monkeypatch, env=_FULL_ENV):
    """Выставляет полный набор переменных окружения через monkeypatch."""
    for name, value in env.items():
        monkeypatch.setenv(name, value)


def test_settings_loads_from_env(monkeypatch) -> None:
    """Настройки загружаются из переменных окружения; дефолты применены."""
    _set_env(monkeypatch)
    settings = Settings(_env_file=None)
    assert settings.opensearch_url == "https://localhost:9200"
    assert settings.opensearch_user == "homelib"
    assert settings.rabbitmq_url == "amqp://user:pass@localhost:5672/"
    # Значения по умолчанию
    assert settings.opensearch_index == "homelib"
    assert settings.opensearch_verify_certs is False
    assert settings.rabbitmq_exchange == "homelib.ingest"
    assert settings.port == 8086
    assert settings.log_level == "INFO"
    assert settings.max_attempts == 5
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
