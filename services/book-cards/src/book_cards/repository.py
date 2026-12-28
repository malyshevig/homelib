"""Слой работы с карточками книг: CRUD-операции над таблицей ``book_cards``.

Функции только фиксируют изменения через ``flush``; управление транзакцией
(commit/rollback) остаётся за вызывающей стороной — FastAPI-эндпоинтом.
Создание идемпотентно по ``sha256``: повтор карточки с известным хешем
возвращает существующую запись и не создаёт дубликат.
"""

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from book_cards.models import BookCard


def _utcnow() -> datetime:
    """Текущее время в UTC для поля created_at."""
    return datetime.now(timezone.utc)


async def create_or_get(
    session: AsyncSession,
    *,
    sha256: str,
    s3_key: str,
    size_bytes: int,
    mime_type: str | None,
    description: str | None = None,
) -> tuple[BookCard, bool]:
    """Создаёт карточку или возвращает существующую по SHA-256.

    Возвращает пару ``(карточка, создана_ли_сейчас)``. Гонка одновременного
    создания того же хеша гасится повторным чтением после нарушения уникальности.
    Описание задаётся только при создании; существующая карточка не изменяется.
    """
    existing = await session.get(BookCard, sha256)
    if existing is not None:
        return existing, False
    card = BookCard(
        sha256=sha256,
        s3_key=s3_key,
        size_bytes=size_bytes,
        mime_type=mime_type,
        description=description,
        created_at=_utcnow(),
    )
    session.add(card)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        existing = await session.get(BookCard, sha256)
        if existing is None:
            raise
        return existing, False
    return card, True


async def get(session: AsyncSession, sha256: str) -> BookCard | None:
    """Возвращает карточку по SHA-256 или ``None``, если её нет."""
    return await session.get(BookCard, sha256)


async def list_cards(
    session: AsyncSession, *, limit: int, offset: int
) -> list[BookCard]:
    """Возвращает страницу карточек в порядке создания."""
    result = await session.execute(
        select(BookCard).order_by(BookCard.created_at).offset(offset).limit(limit)
    )
    return list(result.scalars().all())


async def update_mime_type(
    session: AsyncSession, sha256: str, *, mime_type: str | None
) -> BookCard | None:
    """Обновляет MIME-тип карточки; ``None``, если карточка отсутствует."""
    card = await session.get(BookCard, sha256)
    if card is None:
        return None
    card.mime_type = mime_type
    await session.flush()
    return card


async def delete(session: AsyncSession, sha256: str) -> bool:
    """Удаляет карточку; ``False``, если она отсутствует."""
    card = await session.get(BookCard, sha256)
    if card is None:
        return False
    await session.delete(card)
    await session.flush()
    return True