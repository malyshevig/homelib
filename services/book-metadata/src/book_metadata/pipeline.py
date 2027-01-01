"""Конвейер обработки: от события ``book.converted`` до записи в БД.

Шаги: проверка идемпотентности (запись по sha256) → скачивание Markdown →
извлечение ISBN (пропуск при отсутствии) → получение метаданных (пропуск при
«не найдено») → сохранение в БД. Пропуски штатные (без исключения); сбои
S3/получения метаданных пробрасываются наверх — слой RabbitMQ решает,
повторять ли обработку.
"""

import logging
import os
import tempfile
from datetime import datetime, timezone

from book_metadata import db, isbn
from book_metadata.events import ConvertedBookEvent
from book_metadata.models import BookMetadata
from book_metadata.storage import MarkdownStorage
from book_metadata.tracing import SHA256_ATTRIBUTE, set_span_attribute

logger = logging.getLogger(__name__)

# Значение ``source`` для карточки без библиографии: запись создана из данных
# Telegram (название из caption/имени файла), а не из библиографического сервиса.
# Служит признаком placeholder-карточки при дообогащении.
PLACEHOLDER_SOURCE = "telegram"


async def process_event(
    event: ConvertedBookEvent,
    *,
    session,
    storage: MarkdownStorage,
    cards_client=None,
    metadata_client,
    max_attempts: int = 5,
) -> BookMetadata | None:
    """Обрабатывает событие конвертации; возвращает сохранённые BookMetadata или None.

    Логика (см. изменение book-metadata-fallback-card):
    - обогащённая запись уже есть — пропуск (идемпотентность);
    - метаданные найдены — создать обогащённую запись либо дообогащить
      существующую карточку без библиографии (обновление на месте);
    - метаданные не найдены (нет ISBN либо REST-сервис ответил «не найдено») —
      создать карточку без библиографии (название из caption/имени файла) либо,
      если она уже есть, оставить её без изменений.

    ``metadata_client`` — клиент REST-сервиса метаданных по ISBN.
    """
    # Атрибут книги на консьюмерском спане — для фильтрации трасс по SHA-256
    set_span_attribute(SHA256_ATTRIBUTE, event.sha256)
    existing = await db.get_by_sha256(session, event.sha256)

    # Уже обогащённая запись (не placeholder) — пропуск: повтор не меняет данные
    if existing is not None and existing.source != PLACEHOLDER_SOURCE:
        logger.info("Метаданные книги %s уже есть, пропуск", event.sha256)
        return None

    markdown = await _download_markdown(event.markdown_s3_key, storage)
    isbn_code = isbn.extract_isbn(markdown)

    # Получение метаданных — асинхронный запрос к REST-сервису с повторами.
    # Только если ISBN извлечён; возвращает (метаданные, source) или None.
    result = None
    if isbn_code is not None:
        result = await metadata_client.fetch_metadata(
            isbn_code, max_attempts=max_attempts
        )

    if result:
        meta, source = result
        if existing is not None:
            # Карточка без библиографии — дообогащаем на месте (без дубликата)
            _apply_metadata(existing, isbn_code, meta, source)
            await db.update_metadata(session, existing)
            logger.info(
                "Книга %s дообогащена: ISBN %s (сервис %s)",
                event.sha256, isbn_code, source,
            )
            return existing
        metadata = _build_metadata(event, isbn_code, meta, source)
        await db.save_metadata(session, metadata)
        logger.info("Книга %s обогащена: ISBN %s", event.sha256, isbn_code)
        return metadata

    # Метаданные не найдены: нет ISBN в Markdown либо ISBN не найден ни в одном
    # сервисе цепочки. Если placeholder-карточка уже есть — оставляем без изменений.
    if existing is not None:
        logger.info(
            "Книга %s: метаданные не найдены, карточка без библиографии уже есть — без изменений",
            event.sha256,
        )
        return None

    title = await _resolve_placeholder_title(event, cards_client)
    metadata = _build_placeholder(event, isbn_code, title)
    await db.save_metadata(session, metadata)
    logger.info(
        "Книга %s: метаданные не найдены, создана карточка без библиографии "
        "(title=%r, isbn=%s)",
        event.sha256, metadata.title, metadata.isbn,
    )
    return metadata


async def _download_markdown(s3_key: str, storage: MarkdownStorage) -> str:
    """Скачивает Markdown во временный файл и возвращает его текст."""
    with tempfile.TemporaryDirectory() as tmpdir:
        path = os.path.join(tmpdir, "book.md")
        return await storage.download_markdown(s3_key, path)


def _build_metadata(
    event: ConvertedBookEvent, isbn_code: str, meta: dict, source: str
) -> BookMetadata:
    """Собирает запись BookMetadata из события и ответа REST-сервиса.

    Поля берутся через ``get``: отсутствующие поля (например, описание или
    обложка, которые даёт не каждый сервис) остаются ``None``. ``subjects``
    REST-сервис метаданных не возвращает.
    """
    now = datetime.now(timezone.utc)
    year = meta.get("year")
    return BookMetadata(
        sha256=event.sha256,
        isbn=isbn_code,
        markdown_key=event.markdown_s3_key,
        title=meta.get("title"),
        authors=meta.get("authors"),
        publisher=meta.get("publisher"),
        year=str(year) if year is not None else None,
        description=meta.get("description"),
        cover_url=meta.get("cover_url"),
        subjects=None,
        source=source,
        fetched_at=now,
        created_at=now,
    )


async def _resolve_placeholder_title(
    event: ConvertedBookEvent, cards_client
) -> str | None:
    """Разрешает название карточки без библиографии.

    Цепочка: ``caption`` события → ``filename`` события → ``description``
    карточки в book-cards (fallback для событий без caption/filename, например
    от старого конвертера). При отсутствии всех источников — ``None``.
    """
    title = event.caption or event.filename
    if title is None and cards_client is not None:
        title = await cards_client.get_description(event.sha256)
    return title


def _build_placeholder(
    event: ConvertedBookEvent, isbn_code: str | None, title: str | None
) -> BookMetadata:
    """Собирает карточку без библиографии (placeholder) из данных Telegram.

    Название передано уже разрешённым (:func:`_resolve_placeholder_title`);
    ISBN — извлечённый из Markdown либо ``None``, если ISBN нет.
    ``source = "telegram"`` — признак карточки, созданной без библиографического
    сервиса (отличает её от обогащённой при дообогащении).
    """
    now = datetime.now(timezone.utc)
    return BookMetadata(
        sha256=event.sha256,
        isbn=isbn_code,
        markdown_key=event.markdown_s3_key,
        title=title,
        authors=None,
        publisher=None,
        year=None,
        description=None,
        cover_url=None,
        subjects=None,
        source=PLACEHOLDER_SOURCE,
        fetched_at=now,
        created_at=now,
    )


def _apply_metadata(
    metadata: BookMetadata, isbn_code: str, meta: dict, source: str
) -> None:
    """Применяет ISBN-метаданные к существующей записи на месте (дообогащение).

    Обновляет поля полученной записи (через ``get_by_sha256``); ``created_at``
    сохраняется (момент создания карточки), ``fetched_at`` обновляется. Flush
    выполняет вызывающий через ``db.update_metadata`` — дубликат не создаётся.
    """
    now = datetime.now(timezone.utc)
    year = meta.get("year")
    metadata.isbn = isbn_code
    metadata.title = meta.get("title")
    metadata.authors = meta.get("authors")
    metadata.publisher = meta.get("publisher")
    metadata.year = str(year) if year is not None else None
    metadata.description = meta.get("description")
    metadata.cover_url = meta.get("cover_url")
    metadata.subjects = None  # REST-сервис метаданных не возвращает subjects
    metadata.source = source
    metadata.fetched_at = now
