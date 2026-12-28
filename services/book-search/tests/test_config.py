"""Тесты конфигурации: загрузка из окружения и отказ при отсутствии полей."""

import pytest
from pydantic import ValidationError

from book_search.config import Settings

# Полный набор обязательных переменных для успешной загрузки
_FULL_ENV = {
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
    assert settings.embeddings_url == "http://localhost:8001/v1"
    assert settings.qdrant_url == "http://localhost:6333"
    # Значения по умолчанию
    assert settings.embeddings_model == "BAAI/bge-m3"
    assert settings.qdrant_collection == "homelib"
    assert settings.qdrant_api_key is None
    assert settings.port == 8085
    assert settings.log_level == "INFO"
    assert settings.max_attempts == 5


def test_settings_reads_optional_qdrant_api_key(monkeypatch) -> None:
    """QDRANT_API_KEY — опциональная настройка."""
    _set_env(monkeypatch)
    monkeypatch.setenv("QDRANT_API_KEY", "secret-key")
    settings = Settings(_env_file=None)
    assert settings.qdrant_api_key == "secret-key"


@pytest.mark.parametrize("missing", sorted(_FULL_ENV))
def test_settings_fails_without_required(monkeypatch, missing) -> None:
    """Отсутствие любого обязательного поля — ошибка валидации."""
    _set_env(monkeypatch)
    monkeypatch.delenv(missing)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)
