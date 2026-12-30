"""Тесты конфигурации: загрузка из окружения и отказ при отсутствии полей."""

import pytest
from pydantic import ValidationError

from book_indexer.config import Settings

# Полный набор обязательных переменных для успешной загрузки
_FULL_ENV = {
    "RABBITMQ_URL": "amqp://user:pass@localhost:5672/",
    "S3_ENDPOINT_URL": "http://localhost:9000",
    "S3_BUCKET": "homelib",
    "S3_ACCESS_KEY": "key",
    "S3_SECRET_KEY": "secret",
    "EMBEDDINGS_URL": "http://localhost:8001/v1",
    "QDRANT_URL": "http://localhost:6333",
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
    assert settings.embeddings_url == "http://localhost:8001/v1"
    assert settings.qdrant_url == "http://localhost:6333"
    # Значения по умолчанию
    assert settings.rabbitmq_exchange == "homelib.ingest"
    assert settings.embeddings_model == "BAAI/bge-m3"
    assert settings.qdrant_collection == "homelib"
    assert settings.qdrant_api_key is None
    assert settings.chunk_size == 2000
    assert settings.chunk_overlap == 300
    assert settings.embed_batch_size == 32
    assert settings.health_port == 8084
    assert settings.max_attempts == 5
    assert settings.log_level == "INFO"
    # Дефолты трассировки
    assert settings.tracing_endpoint == "http://localhost:4318/v1/traces"
    assert settings.tracing_enabled is True


def test_settings_reads_optional_qdrant_api_key(monkeypatch) -> None:
    """QDRANT_API_KEY — опциональная настройка."""
    _set_env(monkeypatch)
    monkeypatch.setenv("QDRANT_API_KEY", "secret-key")
    settings = Settings(_env_file=None)
    assert settings.qdrant_api_key == "secret-key"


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
