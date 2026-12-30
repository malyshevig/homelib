"""Конвейер обработки: от события ``book.converted`` до записи в БД.

Шаги: проверка идемпотентности (запись по sha256) → скачивание Markdown →
извлечение ISBN (пропуск при отсутствии) → получение метаданных (пропуск при
«не найдено») → сохранение в БД. Пропуски штатные (без исключения); сбои
S3/получения метаданных пробрасываются наверх — слой RabbitMQ решает,
повторять ли обработку.
"""

import asyncio
import logging
import os
import tempfile
import time
from datetime import datetime, timezone

from book_metadata import db, isbn
from book_metadata.events import ConvertedBookEvent
from book_metadata.models import BookMetadata
from book_metadata.storage import MarkdownStorage
from book_metadata.tracing import SHA256_ATTRIBUTE, set_span_attribute

logger = logging.getLogger(__name__)


async def process_event(
    event: ConvertedBookEvent,
    *,
    session,
    storage: MarkdownStorage,
    metadata_service: str = isbn.DEFAULT_METADATA_SERVICE,
    max_attempts: int = 5,
    sleep=time.sleep,
) -> BookMetadata | None:
    """Обрабатывает событие конвертации; возвращает сохранённые BookMetadata или None при пропуске."""
    # Атрибут книги на консьюмерском спане — для фильтрации трасс по SHA-256
    set_span_attribute(SHA256_ATTRIBUTE, event.sha256)
    if await db.exists_by_sha256(session, event.sha256):
        logger.info("Метаданные книги %s уже есть, пропуск", event.sha256)
        return None

    markdown = await _download_markdown(event.markdown_s3_key, storage)

    isbn_code = isbn.extract_isbn(markdown)
    if isbn_code is None:
        logger.info("Книга %s: ISBN не найден в Markdown, пропуск", event.sha256)
        return None

    # Получение метаданных — сетевая операция с повторами, выносим в поток
    meta = await asyncio.to_thread(
        isbn.fetch_metadata,
        isbn_code,
        service=metadata_service,
        max_attempts=max_attempts,
        sleep=sleep,
    )
    if not meta:
        logger.info(
            "Книга %s: метаданные по ISBN %s не найдены, пропуск",
            event.sha256,
            isbn_code,
        )
        return None

    metadata = _build_metadata(event, isbn_code, meta, metadata_service)
    await db.save_metadata(session, metadata)
    logger.info("Книга %s обогащена: ISBN %s", event.sha256, isbn_code)
    return metadata


async def _download_markdown(s3_key: str, storage: MarkdownStorage) -> str:
    """Скачивает Markdown во временный файл и возвращает его текст."""
    with tempfile.TemporaryDirectory() as tmpdir:
        path = os.path.join(tmpdir, "book.md")
        return await storage.download_markdown(s3_key, path)


def _build_metadata(
    event: ConvertedBookEvent, isbn_code: str, meta: dict, source: str
) -> BookMetadata:
    """Собирает запись BookMetadata из события и ответа веб-сервиса.

    Поля берутся через ``get``: отсутствующие поля (например, описание или
    обложка, которые даёт не каждый сервис) остаются ``None``.
    """
    now = datetime.now(timezone.utc)
    year = meta.get("Year")
    return BookMetadata(
        sha256=event.sha256,
        isbn=isbn_code,
        markdown_key=event.markdown_s3_key,
        title=meta.get("Title"),
        authors=meta.get("Authors"),
        publisher=meta.get("Publisher"),
        year=str(year) if year is not None else None,
        description=meta.get("Description"),
        cover_url=meta.get("Cover"),
        subjects=meta.get("Subjects"),
        source=source,
        fetched_at=now,
        created_at=now,
    )
