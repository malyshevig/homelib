"""Юнит-тесты конфигурации: валидный конфиг и отказ без DATABASE_URL."""

import pytest
from pydantic import ValidationError

from book_cards.config import Settings

# Полный набор переменных окружения для валидного конфига
VALID_ENV = {
    "DATABASE_URL": "postgresql+asyncpg://homelib:secret@db:5432/book_cards",
}


def _apply_env(monkeypatch, **overrides: str) -> None:
    """Выставляет переменные окружения для теста."""
    for key, value in {**VALID_ENV, **overrides}.items():
        monkeypatch.setenv(key, value)


def test_valid_config_with_defaults(monkeypatch) -> None:
    """Полный набор переменных даёт валидный конфиг с дефолтами."""
    _apply_env(monkeypatch)

    settings = Settings(_env_file=None)

    assert settings.database_url.endswith("/book_cards")
    assert settings.log_level == "INFO"
    assert settings.port == 8081


def test_missing_database_url_rejected(monkeypatch) -> None:
    """Отсутствие DATABASE_URL — отказ при создании настроек."""
    _apply_env(monkeypatch)
    monkeypatch.delenv("DATABASE_URL")

    with pytest.raises(ValidationError, match="database_url"):
        Settings(_env_file=None)