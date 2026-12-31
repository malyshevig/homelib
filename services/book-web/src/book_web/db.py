"""Слой чтения PostgreSQL book-metadata: авторы, издательства, карточка книги.

Только чтение библиографических данных (таблица ``book_metadata`` сервиса
book-metadata). Автор хранится в JSON-колонке (список имён), поэтому список
авторов собирается распаковкой JSON; издательство — обычная текстовая колонка
(DISTINCT). Префикс-фильтр — регистронезависимый ``ILIKE 'префикс%'``.
"""

import logging
from typing import Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

logger = logging.getLogger(__name__)


def create_sessionmaker(database_url: str) -> async_sessionmaker:
    """Создаёт сессию-фабрику для чтения book-metadata."""
    engine = create_async_engine(database_url)
    return async_sessionmaker(engine, expire_on_commit=False)


class BookMetadataDB:
    """Чтение авторов, издательств и карточек из book-metadata."""

    def __init__(self, sessionmaker: async_sessionmaker):
        self._sessionmaker = sessionmaker

    async def list_authors(self, prefix: Optional[str] = None) -> list[str]:
        """Уникальные авторы, отсортированные по имени; при ``prefix`` — только начинающиеся с префикса."""
        async with self._sessionmaker() as session:
            result = await session.execute(
                text("SELECT authors FROM book_metadata WHERE authors IS NOT NULL")
            )
            names: set[str] = set()
            for (authors_value,) in result:
                if isinstance(authors_value, list):
                    names.update(str(name) for name in authors_value)
            sorted_names = sorted(names)
            if prefix:
                sorted_names = [name for name in sorted_names if name.startswith(prefix)]
            return sorted_names

    async def list_publishers(self, prefix: Optional[str] = None) -> list[str]:
        """Уникальные издательства; при ``prefix`` — только начинающиеся с префикса."""
        pattern = f"{prefix}%" if prefix else "%"
        async with self._sessionmaker() as session:
            result = await session.execute(
                text(
                    "SELECT DISTINCT publisher FROM book_metadata "
                    "WHERE publisher IS NOT NULL AND publisher ILIKE :pattern "
                    "ORDER BY publisher"
                ),
                {"pattern": pattern},
            )
            return [row.publisher for row in result]

    async def get_card(self, sha256: str) -> Optional[dict]:
        """Библиографическая карточка книги по SHA-256 или ``None``."""
        async with self._sessionmaker() as session:
            result = await session.execute(
                text(
                    "SELECT sha256, isbn, title, authors, publisher, year, "
                    "description, cover_url "
                    "FROM book_metadata WHERE sha256 = :sha256"
                ),
                {"sha256": sha256},
            )
            row = result.first()
            return dict(row._mapping) if row is not None else None

    async def list_sha256s(self) -> set[str]:
        """SHA-256 всех книг с записью метаданных.

        Используется для списка «книги без метаданных»: книги из book-cards,
        отсутствующие в этом множестве, ещё не дошли до каталога.
        """
        async with self._sessionmaker() as session:
            result = await session.execute(text("SELECT sha256 FROM book_metadata"))
            return {row.sha256 for row in result}
