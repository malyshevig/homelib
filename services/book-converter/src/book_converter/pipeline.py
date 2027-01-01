"""Конвейер конвертации: от события ``book.ingested`` до ``book.converted``.

Шаги: проверка уже сконвертированного (идемпотентность по SHA-256) → определение
формата → скачивание книги → конвертация в Markdown → загрузка в S3 → публикация
события. Неподдерживаемый формат и уже сконвертированная книга пропускаются
штатно (без исключения); сбои S3/конвертации пробрасываются наверх — слой
RabbitMQ решает, повторять ли обработку.
"""

import asyncio
import logging
import os
import tempfile

from book_converter.converters import detect_format, get_converter
from book_converter.events import BookConvertedEvent, BookIngestedEvent
from book_converter.rabbitmq import BookEventPublisher
from book_converter.storage import BookStorage
from book_converter.tracing import SHA256_ATTRIBUTE, set_span_attribute

logger = logging.getLogger(__name__)


async def convert_event(
    event: BookIngestedEvent,
    storage: BookStorage,
    publisher: BookEventPublisher,
    converter_for=get_converter,
) -> str:
    """Конвертирует книгу из события импорта; возвращает статус обработки."""
    # Атрибут книги на консьюмерском спане — для фильтрации трасс по SHA-256
    set_span_attribute(SHA256_ATTRIBUTE, event.sha256)
    if await storage.markdown_exists(event.sha256):
        logger.info("Markdown книги %s уже существует, пропуск", event.sha256)
        return "skipped"

    fmt = detect_format(event.mime_type, event.filename)
    if fmt is None:
        logger.info("Книга %s: неподдерживаемый формат, пропуск", event.sha256)
        return "skipped"

    markdown = await _convert_to_markdown(event, storage, fmt, converter_for)
    markdown_key = await storage.upload_markdown(event.sha256, markdown)
    await publisher.publish_converted(
        BookConvertedEvent.now(
            sha256=event.sha256,
            s3_key=event.s3_key,
            markdown_s3_key=markdown_key,
            format=fmt,
            # Проброс названия из данных Telegram для карточки без библиографии
            caption=event.caption,
            filename=event.filename,
        )
    )
    logger.info("Книга %s сконвертирована: %s", event.sha256, markdown_key)
    return "converted"


async def _convert_to_markdown(event, storage, fmt: str, converter_for) -> str:
    """Скачивает книгу во временный файл и конвертирует её в Markdown.

    Конвертация (marker/pandoc) — тяжёлая синхронная операция, поэтому
    выполняется в отдельном потоке, чтобы не блокировать event loop.
    """
    converter = converter_for(fmt)
    with tempfile.TemporaryDirectory() as tmpdir:
        book_path = os.path.join(tmpdir, f"book.{fmt}")
        await storage.download_book(event.s3_key, book_path)
        return await asyncio.to_thread(converter.convert, book_path)