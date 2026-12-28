"""Интеграционные тесты БД-слоя на тестовой PostgreSQL.

Тесты работают с реальной PostgreSQL (``DATABASE_URL``) и откатывают транзакцию,
поэтому не засоряют базу. Без ``DATABASE_URL`` тесты пропускаются.
"""

import os
from datetime import datetime, timezone

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from book_metadata.db import exists_by_sha256, save_metadata
from book_metadata.models import BookMetadata

pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture
async def session():
    """AsyncSession в транзакции, которая откатывается после теста."""
    url = os.environ.get("DATABASE_URL")
    if not url:
        pytest.skip("DATABASE_URL не задан — интеграционный тест БД пропущен")
    engine = create_async_engine(url)
    connection = await engine.connect()
    transaction = await connection.begin()
    session = AsyncSession(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        await session.close()
        await transaction.rollback()
        await connection.close()
        await engine.dispose()


def _metadata(sha256: str) -> BookMetadata:
    """Тестовая запись метаданных с заданным sha256."""
    now = datetime.now(timezone.utc)
    return BookMetadata(
        sha256=sha256,
        isbn="9780306406157",
        title="Тестовая книга",
        authors=["Автор"],
        fetched_at=now,
        created_at=now,
    )


async def test_save_then_exists(session) -> None:
    """После сохранения запись существует по sha256."""
    sha = "b" * 64
    assert await exists_by_sha256(session, sha) is False
    await save_metadata(session, _metadata(sha))
    assert await exists_by_sha256(session, sha) is True


async def test_exists_false_for_unknown(session) -> None:
    """Для неизвестного sha256 записи нет."""
    assert await exists_by_sha256(session, "c" * 64) is False


async def test_saved_fields_persist(session) -> None:
    """Сохранённые поля читаются из базы в той же транзакции."""
    from sqlalchemy import select

    sha = "d" * 64
    await save_metadata(session, _metadata(sha))
    result = await session.execute(select(BookMetadata).where(BookMetadata.sha256 == sha))
    row = result.scalar_one()
    assert row.isbn == "9780306406157"
    assert row.title == "Тестовая книга"
    assert row.authors == ["Автор"]
