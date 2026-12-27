"""Тесты проверки при старте: доступность базы и применённых миграций."""

import pytest

from book_cards import bootstrap
from book_cards.config import Settings

pytestmark = pytest.mark.asyncio


def _maintenance_url(url: str) -> str:
    """URL базы сервиса PostgreSQL (postgres) без таблицы миграций."""
    head = url.rsplit("/", 1)[0]
    return head + "/postgres"


async def test_check_database_succeeds(test_database_url: str) -> None:
    """Проверка подключения к доступной базе не падает."""
    settings = Settings(database_url=test_database_url, _env_file=None)

    await bootstrap.check_database(settings)


async def test_check_migrations_succeeds_when_applied(test_database_url: str) -> None:
    """Проверка миграций проходит, когда ревизия применена."""
    settings = Settings(database_url=test_database_url, _env_file=None)

    await bootstrap.check_migrations(settings)


async def test_check_migrations_fails_when_not_applied(test_database_url: str) -> None:
    """Запуск без применённых миграций завершается понятной ошибкой."""
    settings = Settings(database_url=_maintenance_url(test_database_url), _env_file=None)

    with pytest.raises(bootstrap.StartupError, match="alembic upgrade head"):
        await bootstrap.check_migrations(settings)