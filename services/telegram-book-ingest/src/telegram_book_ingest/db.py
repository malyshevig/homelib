"""Слой работы с состоянием: диалоги, книги и атомарная фиксация обработки.

Все записи сообщения выполняются в одной транзакции сессии: курсор диалога
двигается только вместе с фиксацией книг, поэтому сбой до фиксации не теряет
сообщение, а повторная запись не создаёт дубликатов.
"""

from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from telegram_book_ingest.models import Dialog, IngestedMessage


@dataclass(frozen=True)
class BookPayload:
    """Данные одной книги сообщения для записи в состояние."""

    sha256: str
    s3_key: str
    size_bytes: int
    mime_type: str | None
    filename: str
    caption: str | None


def _utcnow() -> datetime:
    """Текущее время в UTC для полей created_at/updated_at."""
    return datetime.now(timezone.utc)


async def get_or_create_dialog(
    session: AsyncSession,
    *,
    dialog_id: int,
    kind: str,
    title: str | None = None,
    username: str | None = None,
) -> Dialog:
    """Возвращает диалог, создавая запись при первом обнаружении."""
    dialog = await session.get(Dialog, dialog_id)
    if dialog is not None:
        return dialog
    dialog = Dialog(
        id=dialog_id,
        kind=kind,
        title=title,
        username=username,
        updated_at=_utcnow(),
    )
    session.add(dialog)
    await session.flush()
    return dialog


async def get_cursor(session: AsyncSession, dialog_id: int) -> datetime | None:
    """Читает timestamp последнего обработанного сообщения диалога."""
    dialog = await session.get(Dialog, dialog_id)
    return dialog.cursor_message_at if dialog is not None else None


async def is_message_processed(
    session: AsyncSession, dialog_id: int, message_id: int
) -> bool:
    """Проверяет, фиксировалось ли уже это сообщение (для идемпотентности)."""
    result = await session.execute(
        select(IngestedMessage.id)
        .where(
            IngestedMessage.dialog_id == dialog_id,
            IngestedMessage.message_id == message_id,
        )
        .limit(1)
    )
    return result.scalar_one_or_none() is not None


async def record_message(
    session: AsyncSession,
    *,
    dialog_id: int,
    message_id: int,
    message_date: datetime,
    books: list[BookPayload],
    cursor_at: datetime,
) -> None:
    """Атомарно фиксирует сообщения и двигает курсор диалога.

    Карточки книг сохраняются отдельно через REST API сервиса book-cards,
    поэтому здесь фиксируется только факт обработки сообщения. Повторная
    запись той же тройки (dialog_id, message_id, book_sha256) не создаёт
    дубликатов: уже зафиксированное сообщение пропускается.
    """
    for book in books:
        if await _message_exists(session, dialog_id, message_id, book.sha256):
            continue
        session.add(
            IngestedMessage(
                dialog_id=dialog_id,
                message_id=message_id,
                book_sha256=book.sha256,
                filename=book.filename,
                caption=book.caption,
                message_date=message_date,
                publish_status="pending",
                publish_attempts=0,
                created_at=_utcnow(),
            )
        )
    await _advance_cursor(session, dialog_id, cursor_at)
    await session.flush()


async def mark_published(
    session: AsyncSession,
    *,
    dialog_id: int,
    message_id: int,
    sha256: str,
) -> None:
    """Помечает запись ``published`` после успешной публикации события.

    Без этой метки запись остаётся в статусе ``pending``, и фоновая задача
    ретрая (:func:`main._republish_pending`) публикует событие повторно —
    потребители получают дубли каждой книги.
    """
    result = await session.execute(
        select(IngestedMessage).where(
            IngestedMessage.dialog_id == dialog_id,
            IngestedMessage.message_id == message_id,
            IngestedMessage.book_sha256 == sha256,
        )
    )
    record = result.scalar_one_or_none()
    if record is not None:
        record.publish_status = "published"
        record.published_at = _utcnow()


async def _message_exists(
    session: AsyncSession, dialog_id: int, message_id: int, sha256: str
) -> bool:
    """Проверяет, фиксировалось ли уже это сообщение с этой книгой."""
    result = await session.execute(
        select(IngestedMessage.id).where(
            IngestedMessage.dialog_id == dialog_id,
            IngestedMessage.message_id == message_id,
            IngestedMessage.book_sha256 == sha256,
        )
    )
    return result.scalar_one_or_none() is not None


async def _advance_cursor(
    session: AsyncSession, dialog_id: int, cursor_at: datetime
) -> None:
    """Обновляет курсор и время изменения диалога в той же транзакции."""
    dialog = await session.get(Dialog, dialog_id)
    if dialog is None:
        raise ValueError(f"Диалог {dialog_id} не найден")
    dialog.cursor_message_at = cursor_at
    dialog.updated_at = _utcnow()