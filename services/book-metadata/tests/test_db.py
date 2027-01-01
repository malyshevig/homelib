"""Интеграционные тесты БД-слоя на тестовой PostgreSQL.

Тесты работают с реальной PostgreSQL (``DATABASE_URL``) и откатывают транзакцию,
поэтому не засоряют базу. Без ``DATABASE_URL`` тесты пропускаются.
"""

import os
from datetime import datetime, timezone

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from book_metadata.db import (
    exists_by_sha256,
    get_by_sha256,
    save_metadata,
    update_metadata,
)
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


async def test_save_with_null_isbn(session) -> None:
    """Карточка без библиографии: запись с isbn=None сохраняется (модель допускает NULL)."""
    from sqlalchemy import select

    sha = "e" * 64
    now = datetime.now(timezone.utc)
    meta = BookMetadata(
        sha256=sha,
        isbn=None,
        title="Книга без ISBN",
        source="telegram",
        fetched_at=now,
        created_at=now,
    )
    await save_metadata(session, meta)
    result = await session.execute(select(BookMetadata).where(BookMetadata.sha256 == sha))
    row = result.scalar_one()
    assert row.isbn is None
    assert row.source == "telegram"


async def test_get_by_sha256_returns_record(session) -> None:
    """get_by_sha256 возвращает запись по sha256 и None для неизвестного."""
    sha = "f" * 64
    await save_metadata(session, _metadata(sha))

    found = await get_by_sha256(session, sha)
    assert found is not None
    assert found.sha256 == sha
    assert found.isbn == "9780306406157"

    assert await get_by_sha256(session, "9" * 64) is None


async def test_update_metadata_modifies_in_place(session) -> None:
    """update_metadata обновляет запись на месте, не создавая дубликат."""
    from sqlalchemy import func, select

    sha = "a1" + "0" * 62
    await save_metadata(session, _metadata(sha))
    record = await get_by_sha256(session, sha)
    assert record is not None

    # Превращаем обогащённую запись в карточку без библиографии
    record.isbn = None
    record.source = "telegram"
    record.title = "Обновлённая книга"
    await update_metadata(session, record)

    # Та же строка (дубликата нет), изменения сохранены
    count = await session.execute(
        select(func.count()).select_from(BookMetadata).where(BookMetadata.sha256 == sha)
    )
    assert count.scalar_one() == 1
    updated = await get_by_sha256(session, sha)
    assert updated.isbn is None
    assert updated.source == "telegram"
    assert updated.title == "Обновлённая книга"
