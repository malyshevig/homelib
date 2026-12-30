"""Конвейер обработки: от события ``book.converted`` до записи чанков в Qdrant.

Шаги: скачивание Markdown из S3 → разбиение на чанки → эмбеддинги через
внешнюю модель → удаление старых чанков книги по sha256 → запись новых.
Удаление перед записью обеспечивает идемпотентность повторной обработки:
число чанков между версиями книги может меняться, дубликаты исключаются.

Сбои S3/модели/Qdrant пробрасываются наверх — слой RabbitMQ решает,
повторять ли обработку (``process_with_retry``).
"""

import logging
import os
import tempfile

from book_indexer.chunking import split_into_chunks
from book_indexer.events import ConvertedBookEvent
from book_indexer.tracing import SHA256_ATTRIBUTE, set_span_attribute

logger = logging.getLogger(__name__)


async def process_event(
    event: ConvertedBookEvent,
    *,
    storage,
    embeddings,
    store,
    chunk_size: int,
    chunk_overlap: int,
) -> int:
    """Индексирует книгу; возвращает число записанных в Qdrant чанков."""
    # Атрибут книги на консьюмерском спане — для фильтрации трасс по SHA-256
    set_span_attribute(SHA256_ATTRIBUTE, event.sha256)
    markdown = await _download_markdown(event.markdown_s3_key, storage)
    chunks = split_into_chunks(
        markdown, chunk_size=chunk_size, chunk_overlap=chunk_overlap
    )
    if not chunks:
        logger.info("Книга %s: пустой Markdown, нечего индексировать", event.sha256)
        return 0

    vectors = await embeddings.embed(chunks)
    # Идемпотентность: старые чанки книги заменяются новыми
    await store.delete_by_sha256(event.sha256)
    await store.upsert_chunks(
        sha256=event.sha256,
        markdown_s3_key=event.markdown_s3_key,
        chunks=chunks,
        vectors=vectors,
    )
    logger.info("Книга %s проиндексирована: %s чанков", event.sha256, len(chunks))
    return len(chunks)


async def _download_markdown(s3_key: str, storage) -> str:
    """Скачивает Markdown во временный файл и возвращает его текст."""
    with tempfile.TemporaryDirectory() as tmpdir:
        path = os.path.join(tmpdir, "book.md")
        return await storage.download_markdown(s3_key, path)
