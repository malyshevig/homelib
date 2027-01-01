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
from telegram_book_ingest.book_cards_client import BookCardsClient
from telegram_book_ingest.filter import BookCandidate, MessageLike, extract_books
from telegram_book_ingest.publisher import BookEvent, BookPublisher
from telegram_book_ingest.storage import BookStorage, StoredBook
from telegram_book_ingest.tracing import SHA256_ATTRIBUTE, get_tracer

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
    cards_client: BookCardsClient,
    max_size_mb: int,
) -> ProcessResult:
    """Обрабатывает одно сообщение целиком и возвращает итог."""
    if await db.is_message_processed(session, dialog_id, message_id):
        logger.info("Сообщение %s/%s уже обработано, пропуск", dialog_id, message_id)
        return ProcessResult(books=0, published=0, skipped=True)

    candidates = extract_books(message, max_size_mb=max_size_mb)
    if candidates:
        logger.info(
            "Сообщение %s/%s: найдено книжных вложений: %d (%s)",
            dialog_id, message_id, len(candidates),
            ", ".join(f"{c.filename} ({c.size_bytes} байт)" for c in candidates),
        )
    stored_books = []
    for candidate in candidates:
        logger.info(
            "Сообщение %s/%s: скачивание %s", dialog_id, message_id, candidate.filename
        )
        stored = await storage.store(download(candidate), candidate.filename)
        logger.info(
            "Сообщение %s/%s: %s сохранён в S3 (%s, sha256=%s…)",
            dialog_id, message_id, candidate.filename, stored.s3_key, stored.sha256[:12],
        )
        stored_books.append((candidate, stored))
    # Карточки книг сохраняются через REST API до локальной транзакции: при
    # недоступности сервиса карточек исключение пробрасывается и курсор не двигается
    for candidate, stored in stored_books:
        await _ensure_card(
            cards_client, stored, candidate.mime_type, candidate.caption,
            candidate.filename,
        )
        logger.info(
            "Сообщение %s/%s: карточка %s… готова", dialog_id, message_id, stored.sha256[:12]
        )
    await db.record_message(
        session,
        dialog_id=dialog_id,
        message_id=message_id,
        message_date=message.date,
        books=[_payload(c, stored) for c, stored in stored_books],
        cursor_at=message.date,
    )

    published = 0
    tracer = get_tracer()
    for candidate, stored in stored_books:
        # Корневой спан импорта книги — источник единой трассы на книгу во всём
        # конвейере; контекст спана внедряется в заголовки события при публикации.
        with tracer.start_as_current_span("ingest-book") as span:
            span.set_attribute(SHA256_ATTRIBUTE, stored.sha256)
            span.set_attribute("dialog.id", dialog_id)
            span.set_attribute("message.id", message_id)
            event = _event(candidate, stored, dialog_id, dialog_title, dialog_type, message_id, message.date)
            await publisher.publish(event)
            # Помечаем запись опубликованной, иначе фоновый ретрай
            # (_republish_pending) отправит событие повторно — дубль у потребителя.
            await db.mark_published(
                session, dialog_id=dialog_id, message_id=message_id, sha256=stored.sha256
            )
        published += 1
        logger.info(
            "Сообщение %s/%s: событие опубликовано для %s",
            dialog_id, message_id, candidate.filename,
        )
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


async def _ensure_card(
    cards_client: BookCardsClient,
    stored: StoredBook,
    mime_type: str | None,
    description: str | None,
    filename: str | None = None,
) -> None:
    """Гарантирует наличие карточки книги в сервисе book-cards.

    Если карточка с таким SHA-256 уже есть — переиспользуется; иначе создаётся
    через REST API с описанием из текста сообщения. Ошибка сервиса пробрасывается
    наверх: конвейер не должен фиксировать сообщение и двигать курсор без
    сохранённой карточки.
    """
    existing = await cards_client.get_card(stored.sha256)
    if existing is not None:
        return
    await cards_client.create_card(
        sha256=stored.sha256,
        s3_key=stored.s3_key,
        size_bytes=stored.size_bytes,
        mime_type=mime_type,
        description=description,
        filename=filename,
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