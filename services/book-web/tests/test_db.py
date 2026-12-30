"""Интеграционные тесты слоя book-metadata на тестовой PostgreSQL.

Выполняется только при заданной переменной ``BOOK_WEB_TEST_DATABASE_URL``;
иначе пропускается. Создаёт минимальную таблицу ``book_metadata`` (схема,
которую читает book-web), наполняет тестовыми данными и проверяет чтение.
"""

import os

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from book_web.db import BookMetadataDB, create_sessionmaker

_REQUIRED_ENV = "BOOK_WEB_TEST_DATABASE_URL"

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        not os.environ.get(_REQUIRED_ENV),
        reason=f"Интеграционный тест требует {_REQUIRED_ENV}",
    ),
]

# Минимальная схема book_metadata для тестов чтения
_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS book_metadata (
    sha256 TEXT PRIMARY KEY,
    isbn TEXT NOT NULL,
    title TEXT,
    authors JSON,
    publisher TEXT,
    year TEXT,
    description TEXT,
    cover_url TEXT
)
"""

_ROWS = [
    ("a" * 64, "9780306406157", "Dune", '["Frank Herbert"]', "Ace Books", "1965", "Описание", "http://cover/1"),
    ("b" * 64, "9780306406158", "Foundation", '["Isaac Asimov", "Frank Herbert"]', "Gnome Press", "1951", None, None),
]


@pytest_asyncio.fixture
async def db():
    """BookMetadataDB на тестовой базе с очищенной и наполненной таблицей."""
    url = os.environ[_REQUIRED_ENV]
    engine = create_async_engine(url)
    async with engine.begin() as conn:
        await conn.execute(text(_CREATE_TABLE))
        await conn.execute(text("TRUNCATE book_metadata"))
        for row in _ROWS:
            await conn.execute(
                text(
                    "INSERT INTO book_metadata "
                    "(sha256, isbn, title, authors, publisher, year, description, cover_url) "
                    "VALUES (:sha256, :isbn, :title, CAST(:authors AS json), :publisher, :year, :description, :cover_url)"
                ),
                dict(zip(
                    ["sha256", "isbn", "title", "authors", "publisher", "year", "description", "cover_url"],
                    row,
                )),
            )
    yield BookMetadataDB(create_sessionmaker(url))
    async with engine.begin() as conn:
        await conn.execute(text("TRUNCATE book_metadata"))
    await engine.dispose()


async def test_list_authors_all(db: BookMetadataDB) -> None:
    """Без префикса — все уникальные авторы, отсортированные."""
    authors = await db.list_authors()
    assert authors == ["Frank Herbert", "Isaac Asimov"]


async def test_list_authors_prefix(db: BookMetadataDB) -> None:
    """Префикс-фильтр по первым символам имени."""
    assert await db.list_authors("Frank") == ["Frank Herbert"]
    assert await db.list_authors("Isaac") == ["Isaac Asimov"]
    assert await db.list_authors("Нет such") == []


async def test_list_publishers_all(db: BookMetadataDB) -> None:
    """Без префикса — все уникальные издательства."""
    assert await db.list_publishers() == ["Ace Books", "Gnome Press"]


async def test_list_publishers_prefix(db: BookMetadataDB) -> None:
    """Префикс-фильтр по первым символам названия (регистронезависимый)."""
    assert await db.list_publishers("ace") == ["Ace Books"]
    assert await db.list_publishers("Gnome") == ["Gnome Press"]


async def test_get_card_found(db: BookMetadataDB) -> None:
    """Карточка существующей книги возвращает библиографические поля."""
    card = await db.get_card("a" * 64)
    assert card is not None
    assert card["title"] == "Dune"
    assert card["isbn"] == "9780306406157"
    assert card["authors"] == ["Frank Herbert"]
    assert card["publisher"] == "Ace Books"
    assert card["year"] == "1965"


async def test_get_card_missing(db: BookMetadataDB) -> None:
    """Карточка отсутствующей книги — None."""
    assert await db.get_card("c" * 64) is None
