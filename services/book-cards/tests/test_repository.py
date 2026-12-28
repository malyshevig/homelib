"""Интеграционные тесты CRUD-слоя карточек книг на реальной PostgreSQL."""

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from book_cards import repository

pytestmark = pytest.mark.asyncio

SHA_A = "a" * 64
SHA_B = "b" * 64


async def test_create_or_get_creates_new_card(session: AsyncSession) -> None:
    """Создание новой карточки возвращает её и флаг создания."""
    card, created = await repository.create_or_get(
        session, sha256=SHA_A, s3_key="books/a.epub", size_bytes=100, mime_type="epub"
    )

    assert created is True
    assert card.sha256 == SHA_A
    assert card.s3_key == "books/a.epub"


async def test_create_or_get_saves_description(session: AsyncSession) -> None:
    """Описание сохраняется при создании карточки."""
    card, created = await repository.create_or_get(
        session,
        sha256=SHA_A,
        s3_key="books/a.epub",
        size_bytes=100,
        mime_type="epub",
        description="Описание книги из сообщения",
    )

    assert created is True
    assert card.description == "Описание книги из сообщения"


async def test_create_or_get_idempotent_keeps_description(session: AsyncSession) -> None:
    """Дедупликация не изменяет описание существующей карточки."""
    await repository.create_or_get(
        session,
        sha256=SHA_A,
        s3_key="books/a.epub",
        size_bytes=100,
        mime_type="epub",
        description="Первое описание",
    )
    card, created = await repository.create_or_get(
        session,
        sha256=SHA_A,
        s3_key="books/a.epub",
        size_bytes=100,
        mime_type="epub",
        description="Второе описание",
    )

    assert created is False
    assert card.description == "Первое описание"


async def test_create_or_get_is_idempotent(session: AsyncSession) -> None:
    """Повторный тот же SHA-256 не создаёт дубликат и возвращает существующую."""
    await repository.create_or_get(
        session, sha256=SHA_A, s3_key="books/a.epub", size_bytes=100, mime_type="epub"
    )
    card, created = await repository.create_or_get(
        session, sha256=SHA_A, s3_key="books/a.epub", size_bytes=100, mime_type="epub"
    )

    assert created is False
    assert card.sha256 == SHA_A


async def test_get_returns_card_or_none(session: AsyncSession) -> None:
    """Чтение возвращает карточку и None для отсутствующей."""
    await repository.create_or_get(
        session, sha256=SHA_A, s3_key="books/a.epub", size_bytes=100, mime_type=None
    )

    assert await repository.get(session, SHA_A) is not None
    assert await repository.get(session, SHA_B) is None


async def test_list_cards_paginates(session: AsyncSession) -> None:
    """Список возвращает карточки в пределах страницы."""
    for index in range(3):
        await repository.create_or_get(
            session,
            sha256=chr(ord("a") + index) * 64,
            s3_key=f"books/{index}.epub",
            size_bytes=10,
            mime_type=None,
        )

    page = await repository.list_cards(session, limit=2, offset=0)

    assert len(page) == 2


async def test_update_mime_type_changes_value(session: AsyncSession) -> None:
    """Обновление MIME-типа изменяет карточку."""
    await repository.create_or_get(
        session, sha256=SHA_A, s3_key="books/a.epub", size_bytes=100, mime_type=None
    )

    card = await repository.update_mime_type(session, SHA_A, mime_type="application/pdf")

    assert card is not None
    assert card.mime_type == "application/pdf"


async def test_update_missing_card_returns_none(session: AsyncSession) -> None:
    """Обновление отсутствующей карточки возвращает None."""
    assert await repository.update_mime_type(session, SHA_B, mime_type="epub") is None


async def test_delete_removes_card(session: AsyncSession) -> None:
    """Удаление убирает карточку и возвращает True."""
    await repository.create_or_get(
        session, sha256=SHA_A, s3_key="books/a.epub", size_bytes=100, mime_type=None
    )

    deleted = await repository.delete(session, SHA_A)

    assert deleted is True
    assert await repository.get(session, SHA_A) is None


async def test_delete_missing_card_returns_false(session: AsyncSession) -> None:
    """Удаление отсутствующей карточки возвращает False."""
    assert await repository.delete(session, SHA_B) is False