"""Интеграционные тесты слоя состояния: идемпотентность записи в одной транзакции.

Тесты работают с реальной PostgreSQL (DATABASE_URL) и откатывают транзакцию,
поэтому не засоряют базу. Без DATABASE_URL тесты пропускаются.
"""

import os
from datetime import datetime, timezone

import pytest
import pytest_asyncio
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from telegram_book_ingest import db
from telegram_book_ingest.models import Dialog, IngestedMessage

pytestmark = pytest.mark.asyncio

MESSAGE_DATE = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
CURSOR_AT = datetime(2026, 1, 1, 12, 5, tzinfo=timezone.utc)


def _book(sha: str, name: str = "book.epub") -> db.BookPayload:
    """Тестовая книга с детерминированными полями."""
    return db.BookPayload(
        sha256=sha,
        s3_key=f"books/{sha}.epub",
        size_bytes=1024,
        mime_type="epub",
        filename=name,
        caption="Название",
    )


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


async def _count(session: AsyncSession, model) -> int:
    """Число строк таблицы модели."""
    return (await session.execute(select(func.count()).select_from(model))).scalar_one()


async def test_get_or_create_dialog_creates_once(session: AsyncSession) -> None:
    """Повторный вызов не создаёт дубль диалога."""
    await db.get_or_create_dialog(session, dialog_id=100, kind="channel", username="ch")
    await db.get_or_create_dialog(session, dialog_id=100, kind="channel", username="ch")

    assert await _count(session, Dialog) == 1


async def test_get_cursor_none_for_new_dialog(session: AsyncSession) -> None:
    """У нового диалога курсор ещё не задан."""
    await db.get_or_create_dialog(session, dialog_id=101, kind="channel")

    assert await db.get_cursor(session, 101) is None


async def test_record_message_writes_message_and_cursor(session: AsyncSession) -> None:
    """Запись сообщения создаёт факт сообщения и двигает курсор."""
    await db.get_or_create_dialog(session, dialog_id=102, kind="channel")

    await db.record_message(
        session,
        dialog_id=102,
        message_id=1,
        message_date=MESSAGE_DATE,
        books=[_book("a" * 64)],
        cursor_at=CURSOR_AT,
    )

    assert await _count(session, IngestedMessage) == 1
    assert await db.get_cursor(session, 102) == CURSOR_AT


async def test_mark_published_sets_status(session: AsyncSession) -> None:
    """mark_published переводит запись из pending в published с published_at."""
    await db.get_or_create_dialog(session, dialog_id=103, kind="channel")
    sha = "b" * 64
    await db.record_message(
        session,
        dialog_id=103,
        message_id=1,
        message_date=MESSAGE_DATE,
        books=[_book(sha)],
        cursor_at=CURSOR_AT,
    )

    record = (
        await session.execute(
            select(IngestedMessage).where(IngestedMessage.book_sha256 == sha)
        )
    ).scalar_one()
    assert record.publish_status == "pending"
    assert record.published_at is None

    await db.mark_published(session, dialog_id=103, message_id=1, sha256=sha)

    assert record.publish_status == "published"
    assert record.published_at is not None


async def test_record_message_is_idempotent(session: AsyncSession) -> None:
    """Повторная запись той же книги не создаёт дубликатов."""
    await db.get_or_create_dialog(session, dialog_id=103, kind="channel")
    books = [_book("b" * 64)]

    await db.record_message(
        session,
        dialog_id=103,
        message_id=7,
        message_date=MESSAGE_DATE,
        books=books,
        cursor_at=CURSOR_AT,
    )
    await db.record_message(
        session,
        dialog_id=103,
        message_id=7,
        message_date=MESSAGE_DATE,
        books=books,
        cursor_at=CURSOR_AT,
    )

    assert await _count(session, IngestedMessage) == 1


async def test_record_message_multiple_books(session: AsyncSession) -> None:
    """Несколько книг одного сообщения дают несколько фактов обработки."""
    await db.get_or_create_dialog(session, dialog_id=104, kind="channel")

    await db.record_message(
        session,
        dialog_id=104,
        message_id=9,
        message_date=MESSAGE_DATE,
        books=[_book("c" * 64, "one.epub"), _book("d" * 64, "two.pdf")],
        cursor_at=CURSOR_AT,
    )

    assert await _count(session, IngestedMessage) == 2