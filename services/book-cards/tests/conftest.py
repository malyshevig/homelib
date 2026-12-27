"""Общие фикстуры тестов book-cards.

Интеграционные тесты работают с реальной PostgreSQL (DATABASE_URL или
TEST_DATABASE_URL) и очищают таблицу ``book_cards`` до и после теста, поэтому
не засоряют базу. Без URL базы тесты пропускаются.
"""

import os

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from book_cards.app import create_app
from book_cards.config import Settings
from book_cards.models import Base


def _database_url() -> str:
    """URL тестовой базы; без неё интеграционный тест пропускается."""
    url = os.environ.get("TEST_DATABASE_URL") or os.environ.get("DATABASE_URL")
    if not url:
        pytest.skip("DATABASE_URL не задан — интеграционный тест пропущен")
    return url


@pytest.fixture
def test_database_url() -> str:
    """URL тестовой базы для тестов, которым нужна только строка подключения."""
    return _database_url()


async def _reset(url: str) -> None:
    """Гарантирует наличие таблицы и очищает её."""
    engine = create_async_engine(url)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
        await connection.execute(text("TRUNCATE TABLE book_cards"))
    await engine.dispose()


@pytest_asyncio.fixture
async def session():
    """AsyncSession к тестовой базе с очисткой до и после теста."""
    url = _database_url()
    await _reset(url)
    engine = create_async_engine(url)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as active:
        yield active
    await engine.dispose()
    await _reset(url)


@pytest_asyncio.fixture
async def client():
    """httpx-клиент к приложению на очищенной тестовой базе."""
    url = _database_url()
    await _reset(url)
    app = create_app(Settings(database_url=url, _env_file=None))
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
    await _reset(url)