"""Тесты конфигурации: загрузка из окружения и отказ при отсутствии полей."""

import pytest
from pydantic import ValidationError

from book_web.config import Settings

# Полный набор обязательных переменных для успешной загрузки
_FULL_ENV = {
    "OPENSEARCH_URL": "https://localhost:9200",
    "OPENSEARCH_USER": "homelib",
    "OPENSEARCH_PASSWORD": "secret",
    "BOOK_METADATA_DATABASE_URL": "postgresql+asyncpg://u:p@localhost:5432/book_metadata",
    "BOOK_CARDS_URL": "http://localhost:8081",
    "S3_ENDPOINT_URL": "http://localhost:9000",
    "S3_BUCKET": "homelib",
    "S3_ACCESS_KEY": "key",
    "S3_SECRET_KEY": "secret",
    "RABBITMQ_URL": "amqp://guest:guest@localhost:5672/",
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
    assert settings.book_metadata_database_url.startswith("postgresql+asyncpg://")
    # Значения по умолчанию
    assert settings.opensearch_index == "homelib"
    assert settings.opensearch_verify_certs is False
    assert settings.port == 8087
    assert settings.log_level == "INFO"


@pytest.mark.parametrize("missing", sorted(_FULL_ENV))
def test_settings_fails_without_required(monkeypatch, missing) -> None:
    """Отсутствие любого обязательного поля — ошибка валидации."""
    _set_env(monkeypatch)
    monkeypatch.delenv(missing)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)
