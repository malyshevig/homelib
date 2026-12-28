"""Слой БД: движок, сессии, сохранение метаданных и проверка по sha256.

Функции принимают ``AsyncSession`` — транзакцией управляет вызывающая сторона
(конвейер): flush происходит в транзакции вызывающего, commit — им. Идемпотентность
обеспечивается проверкой наличия записи по ``sha256`` и UNIQUE-ограничением.
"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from book_metadata.models import BookMetadata


def create_engine(database_url: str):
    """Создаёт асинхронный движок PostgreSQL (драйвер asyncpg)."""
    return create_async_engine(database_url)


def create_sessionmaker(engine) -> async_sessionmaker:
    """Создаёт фабрику сессий, привязанную к движку."""
    return async_sessionmaker(engine, expire_on_commit=False)


async def exists_by_sha256(session: AsyncSession, sha256: str) -> bool:
    """Проверяет, есть ли уже запись метаданных книги (ключ идемпотентности)."""
    result = await session.execute(
        select(BookMetadata.id).where(BookMetadata.sha256 == sha256).limit(1)
    )
    return result.scalar_one_or_none() is not None


async def save_metadata(session: AsyncSession, metadata: BookMetadata) -> None:
    """Сохраняет запись метаданных (flush в транзакции вызывающего)."""
    session.add(metadata)
    await session.flush()
