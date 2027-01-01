"""Конвейер обработки: от события ``book.meta_ready`` до документа в OpenSearch.

Шаг один: из библиографических метаданных события собирается документ книги и
индексируется в OpenSearch. Идентификатор документа — ``sha256``, поэтому
повторная обработка той же книги заменяет документ (идемпотентно, без дублей).

Сбои OpenSearch пробрасываются наверх — слой RabbitMQ решает, повторять ли
обработку (``process_with_retry``).
"""

import logging

from book_catalog.events import MetaReadyEvent
from book_catalog.tracing import SHA256_ATTRIBUTE, set_span_attribute

logger = logging.getLogger(__name__)


async def process_event(event: MetaReadyEvent, *, store) -> None:
    """Индексирует книгу в OpenSearch; повтор той же книги идемпотентен."""
    # Атрибут книги на консьюмерском спане — для фильтрации трасс по SHA-256
    set_span_attribute(SHA256_ATTRIBUTE, event.sha256)
    await store.index_book(_build_document(event))
    logger.info("Книга %s проиндексирована в каталоге", event.sha256)


def _build_document(event: MetaReadyEvent) -> dict:
    """Собирает документ OpenSearch из события ``book.meta_ready``."""
    return {
        "sha256": event.sha256,
        "isbn": event.isbn,
        "markdown_s3_key": event.markdown_s3_key,
        "title": event.title,
        "authors": event.authors,
        "publisher": event.publisher,
        "year": event.year,
        "filename": event.filename,
        "description": event.description,
    }
