"""Конвейер обработки сообщения: фильтр → загрузка → БД → публикация.

Связывает существующие модули в один проход по сообщению. Идемпотентность:
уже зафиксированное сообщение пропускается без повторного скачивания и
публикации; сообщение без книжных вложений не создаёт записей, но сдвигает
курсор диалога (timestamp), чтобы не обрабатываться повторно.
"""

import logging
from dataclasses import dataclass
from typing import Callable, Iterable

from sqlalchemy.ext.asyncio import AsyncSession

from telegram_book_ingest import db
from telegram_book_ingest.filter import BookCandidate, MessageLike, extract_books
from telegram_book_ingest.publisher import BookEvent, BookPublisher
from telegram_book_ingest.storage import BookStorage

logger = logging.getLogger(__name__)

# download(candidate) → потоковые байты файла книги
Downloader = Callable[[BookCandidate], Iterable[bytes]]


@dataclass(frozen=True)
class ProcessResult:
    """Итог обработки одного сообщения."""

    books: int
    published: int
    skipped: bool


async def process_message(
    *,
    message: MessageLike,
    dialog_id: int,
    dialog_title: str | None,
    dialog_type: str,
    message_id: int,
    download: Downloader,
    storage: BookStorage,
    session: AsyncSession,
    publisher: BookPublisher,
    max_size_mb: int,
) -> ProcessResult:
    """Обрабатывает одно сообщение целиком и возвращает итог."""
    if await db.is_message_processed(session, dialog_id, message_id):
        logger.info("Сообщение %s/%s уже обработано, пропуск", dialog_id, message_id)
        return ProcessResult(books=0, published=0, skipped=True)

    candidates = extract_books(message, max_size_mb=max_size_mb)
    stored_books = []
    for candidate in candidates:
        stored = await storage.store(download(candidate), candidate.filename)
        stored_books.append((candidate, stored))
    await db.record_message(
        session,
        dialog_id=dialog_id,
        message_id=message_id,
        message_date=message.date,
        books=[_payload(c, stored) for c, stored in stored_books],
        cursor_at=message.date,
    )

    published = 0
    for candidate, stored in stored_books:
        event = _event(candidate, stored, dialog_id, dialog_title, dialog_type, message_id, message.date)
        await publisher.publish(event)
        published += 1
    return ProcessResult(books=len(candidates), published=published, skipped=False)


def _payload(candidate: BookCandidate, stored) -> db.BookPayload:
    """Связывает сохранённый файл с метаданными кандидата для записи в БД."""
    return db.BookPayload(
        sha256=stored.sha256,
        s3_key=stored.s3_key,
        size_bytes=stored.size_bytes,
        mime_type=candidate.mime_type,
        filename=candidate.filename,
        caption=candidate.caption,
    )


def _event(candidate, stored, dialog_id, dialog_title, dialog_type, message_id, date) -> BookEvent:
    """Собирает событие публикации из кандидата, сохранённого файла и сообщения."""
    return BookEvent(
        dialog_id=dialog_id,
        dialog_title=dialog_title,
        dialog_type=dialog_type,
        message_id=message_id,
        message_date=date,
        caption=candidate.caption,
        filename=candidate.filename,
        mime_type=candidate.mime_type,
        size_bytes=stored.size_bytes,
        sha256=stored.sha256,
        s3_key=stored.s3_key,
        ingested_at=date,
    )