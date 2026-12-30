"""Тесты конфигурации: загрузка из окружения и отказ при отсутствии полей."""

import pytest
from pydantic import ValidationError

from book_rag.config import Settings

# Полный набор обязательных переменных для успешной загрузки
_FULL_ENV = {
    "BOOK_SEARCH_URL": "http://localhost:8085",
    "OPENSEARCH_URL": "https://localhost:9200",
    "OPENSEARCH_USER": "homelib",
    "OPENSEARCH_PASSWORD": "secret",
}


def _set_env(monkeypatch, env=_FULL_ENV):
    """Выставляет полный набор переменных окружения через monkeypatch."""
    for name, value in env.items():
        monkeypatch.setenv(name, value)


def test_settings_loads_from_env(monkeypatch) -> None:
    """Настройки загружаются из окружения; дефолты применены."""
    _set_env(monkeypatch)
    settings = Settings(_env_file=None)
    assert settings.book_search_url == "http://localhost:8085"
    # Значения по умолчанию
    assert settings.llm_url == "http://chuk:8000/v1"
    assert settings.llm_model == "Qwen/Qwen4-35B-A3B-FP8"
    assert settings.llm_api_key == "EMPTY"
    assert settings.opensearch_index == "homelib"
    assert settings.top_k == 5
    assert settings.port == 8088
    assert settings.log_level == "INFO"


@pytest.mark.parametrize("missing", sorted(_FULL_ENV))
def test_settings_fails_without_required(monkeypatch, missing) -> None:
    """Отсутствие любого обязательного поля — ошибка валидации."""
    _set_env(monkeypatch)
    monkeypatch.delenv(missing)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)
