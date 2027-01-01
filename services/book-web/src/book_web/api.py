"""REST API сервиса book-web: поиск книг, авторы, издательства, карточка, первая страница.

Источники: поиск книг — OpenSearch; авторы/издательства/карточка — PostgreSQL
book-metadata; s3_key/mime_type и рендер первой страницы — book-cards + S3 +
PyMuPDF. Ошибки источников приводятся к 5xx (процесс не падает); отсутствующая
книга — 404. Для не-PDF первая страница — заглушка (без ошибки).
"""

import asyncio
from urllib.parse import quote

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import Response, StreamingResponse

from book_web.first_page import placeholder_png
from book_web.health import HealthCheck, add_health_routes

# Максимум книг на страницу поиска
_MAX_LIMIT = 100


def create_app(
    search,
    metadata_db,
    cards_client,
    first_page,
    markdown_storage,
    publisher,
    checks,
    semantic_search=None,
) -> FastAPI:
    """Создаёт FastAPI-приложение с API и health-эндпоинтами.

    ``search`` — BookSearch (OpenSearch), ``metadata_db`` — BookMetadataDB,
    ``cards_client`` — BookCardsClient, ``first_page`` — FirstPageRenderer,
    ``markdown_storage`` — MarkdownStorage (проверка markdown в S3),
    ``publisher`` — BookEventPublisher (RabbitMQ),
    ``checks`` — именованные проверки готовности (OpenSearch, S3),
    ``semantic_search`` — SemanticSearchClient (book-search); опционален, без
    него эндпоинт семантического поиска отдаёт 503.
    """
    app = FastAPI(title="book-web")
    add_health_routes(app, checks)

    @app.get("/api/books")
    async def list_books(
        q: str | None = None,
        title: str | None = None,
        author: str | None = None,
        publisher: str | None = None,
        year: str | None = None,
        isbn: str | None = None,
        filename: str | None = None,
        description: str | None = None,
        limit: int = Query(20, ge=1, le=_MAX_LIMIT),
        offset: int = Query(0, ge=0),
    ):
        fields = _build_search_fields(
            title=title, author=author, publisher=publisher, year=year,
            isbn=isbn, filename=filename, description=description,
        )
        try:
            books = await search.search(q, fields=fields, limit=limit, offset=offset)
        except Exception as exc:  # noqa: BLE001 — сбой OpenSearch = 503
            raise HTTPException(status_code=503, detail=f"OpenSearch недоступен: {exc}") from exc
        # Дата получения — из book-cards по sha256; при недоступности сервиса
        # список отдаётся без даты (не 5xx: поиск важнее даты)
        if books:
            try:
                cards = await cards_client.list_books()
                created_at_by_sha = {c["sha256"]: c.get("created_at") for c in cards}
                for book in books:
                    book["created_at"] = created_at_by_sha.get(book["sha256"])
            except Exception:  # noqa: BLE001 — сбой book-cards = список без даты
                pass
        return books

    @app.get("/api/semantic-search")
    async def semantic_search_results(
        q: str = Query(..., min_length=1),
        top_k: int = Query(10, ge=1, le=50),
    ):
        # Семантический поиск по смыслу через book-search (Qdrant + эмбеддинги).
        if semantic_search is None:
            raise HTTPException(status_code=503, detail="Семантический поиск не настроен")
        try:
            results = await semantic_search.search(q, top_k=top_k)
        except Exception as exc:  # noqa: BLE001 — сбой book-search = 503
            raise HTTPException(status_code=503, detail=f"book-search недоступен: {exc}") from exc
        # Вектор эмбеддинга фронтенду не нужен — отбрасываем
        return [
            {
                "text": item.get("text"),
                "sha256": item.get("sha256"),
                "markdown_s3_key": item.get("markdown_s3_key"),
            }
            for item in results
        ]

    @app.get("/api/authors")
    async def list_authors(q: str | None = None):
        try:
            return await metadata_db.list_authors(q)
        except Exception as exc:  # noqa: BLE001 — сбой book-metadata = 503
            raise HTTPException(status_code=503, detail=f"book-metadata недоступен: {exc}") from exc

    @app.get("/api/publishers")
    async def list_publishers(q: str | None = None):
        try:
            return await metadata_db.list_publishers(q)
        except Exception as exc:  # noqa: BLE001 — сбой book-metadata = 503
            raise HTTPException(status_code=503, detail=f"book-metadata недоступен: {exc}") from exc

    @app.get("/api/books/without-metadata")
    async def list_books_without_metadata(limit: int = Query(100, ge=1, le=_MAX_LIMIT)):
        """Книги из book-cards, отсутствующие в book_metadata (не дошли до каталога).

        Определяется ДО ``/api/books/{sha256}``, иначе FastAPI сматчит
        ``without-metadata`` как ``sha256``.
        """
        try:
            all_books = await cards_client.list_books()
        except Exception as exc:  # noqa: BLE001 — сбой book-cards = 502
            raise HTTPException(status_code=502, detail=f"book-cards недоступен: {exc}") from exc
        try:
            with_metadata = await metadata_db.list_sha256s()
        except Exception as exc:  # noqa: BLE001 — сбой book-metadata = 503
            raise HTTPException(status_code=503, detail=f"book-metadata недоступен: {exc}") from exc

        missing = [b for b in all_books if b.get("sha256") not in with_metadata]
        result = []
        for book in missing[:limit]:
            sha = book.get("sha256")
            result.append(
                {
                    "sha256": sha,
                    "s3_key": book.get("s3_key"),
                    "mime_type": book.get("mime_type"),
                    "size_bytes": book.get("size_bytes"),
                    "filename": book.get("filename"),
                    "description": book.get("description"),
                    "created_at": book.get("created_at"),
                    "has_markdown": await markdown_storage.markdown_exists(sha),
                }
            )
        return result

    @app.get("/api/books/{sha256}")
    async def get_book(sha256: str):
        try:
            card = await metadata_db.get_card(sha256)
        except Exception as exc:  # noqa: BLE001 — сбой book-metadata = 503
            raise HTTPException(status_code=503, detail=f"book-metadata недоступен: {exc}") from exc
        if card is None:
            raise HTTPException(status_code=404, detail="Книга не найдена")
        # Дополняем данными файла из book-cards (имя, размер, MIME); при
        # недоступности book-cards отдаём библиографию без данных файла
        try:
            file_card = await cards_client.get_card(sha256)
        except Exception:  # noqa: BLE001 — сбой book-cards = нет данных файла
            file_card = None
        if file_card:
            card["filename"] = file_card.get("filename")
            card["size_bytes"] = file_card.get("size_bytes")
            card["mime_type"] = file_card.get("mime_type")
        return card

    @app.get("/api/books/{sha256}/first-page")
    async def get_first_page(sha256: str):
        try:
            card = await cards_client.get_card(sha256)
        except Exception as exc:  # noqa: BLE001 — сбой book-cards = 502
            raise HTTPException(status_code=502, detail=f"book-cards недоступен: {exc}") from exc
        if card is None:
            raise HTTPException(status_code=404, detail="Книга не найдена")
        try:
            png = await first_page.get_first_page(card["s3_key"], card.get("mime_type"))
        except Exception as exc:  # noqa: BLE001 — сбой рендера = 502
            raise HTTPException(status_code=502, detail=f"Не удалось отрендерить первую страницу: {exc}") from exc
        # Для не-PDF — заглушка (без ошибки)
        return Response(content=png if png is not None else placeholder_png(), media_type="image/png")

    @app.get("/api/books/{sha256}/download")
    async def download_book(sha256: str):
        """Скачивание оригинала книги из S3 с именем файла в Content-Disposition."""
        try:
            card = await cards_client.get_card(sha256)
        except Exception as exc:  # noqa: BLE001 — сбой book-cards = 502
            raise HTTPException(status_code=502, detail=f"book-cards недоступен: {exc}") from exc
        if card is None:
            raise HTTPException(status_code=404, detail="Книга не найдена")
        s3_key = card.get("s3_key")
        if not s3_key:
            raise HTTPException(status_code=404, detail="У книги нет файла в хранилище")
        try:
            body = await asyncio.to_thread(markdown_storage.get_object_body, s3_key)
        except Exception as exc:  # noqa: BLE001 — сбой S3 = 502
            raise HTTPException(status_code=502, detail=f"S3 недоступен: {exc}") from exc
        filename = card.get("filename") or _filename_from_key(s3_key) or sha256
        mime_type = card.get("mime_type") or "application/octet-stream"
        return StreamingResponse(
            _iter_s3_chunks(body),
            media_type=mime_type,
            headers={"Content-Disposition": _content_disposition(filename)},
        )

    @app.post("/api/books/{sha256}/reprocess")
    async def reprocess_book(sha256: str):
        """Повторная обработка книги: публикация book.converted или book.ingested."""
        try:
            card = await cards_client.get_card(sha256)
        except Exception as exc:  # noqa: BLE001 — сбой book-cards = 502
            raise HTTPException(status_code=502, detail=f"book-cards недоступен: {exc}") from exc
        if card is None:
            raise HTTPException(status_code=404, detail="Книга не найдена")

        s3_key = card.get("s3_key")
        mime_type = card.get("mime_type")
        # Название из данных Telegram (описание карточки = caption сообщения) —
        # для создания карточки без библиографии у потребителя
        caption = card.get("description")
        # Имя исходного файла из карточки — для каталожного поиска (индекс)
        filename = card.get("filename")
        # markdown_exists не бросает (ошибку S3 трактует как «markdown нет»)
        has_markdown = await markdown_storage.markdown_exists(sha256)

        try:
            if has_markdown:
                await publisher.publish_converted(
                    sha256=sha256,
                    s3_key=s3_key,
                    markdown_s3_key=f"markdown/{sha256}.md",
                    fmt=_detect_format(s3_key, mime_type),
                    caption=caption,
                    filename=filename,
                )
            else:
                await publisher.publish_ingested(
                    sha256=sha256,
                    s3_key=s3_key,
                    mime_type=mime_type,
                    filename=filename or _filename_from_key(s3_key),
                    caption=caption,
                )
        except Exception as exc:  # noqa: BLE001 — сбой RabbitMQ = 503
            raise HTTPException(status_code=503, detail=f"RabbitMQ недоступен: {exc}") from exc

        return {"status": "reprocess_scheduled", "sha256": sha256, "has_markdown": has_markdown}

    return app


# Расширения поддерживаемых книжных форматов (для поля format события)
_KNOWN_FORMATS = frozenset({"pdf", "epub", "fb2", "djvu", "mobi", "azw3"})


def _detect_format(s3_key: str | None, mime_type: str | None) -> str:
    """Формат книги по расширению s3_key либо MIME-типу; дефолт — pdf."""
    if s3_key and "." in s3_key:
        ext = s3_key.rsplit(".", 1)[-1].lower()
        if ext in _KNOWN_FORMATS:
            return ext
    if mime_type == "application/epub+zip":
        return "epub"
    return "pdf"


def _filename_from_key(s3_key: str | None) -> str | None:
    """Имя файла из ключа S3 (последний сегмент пути) или ``None``."""
    if not s3_key:
        return None
    return s3_key.rsplit("/", 1)[-1] or None


# Параметр запроса → поле индекса OpenSearch (автор в индексе — ``authors``)
_SEARCH_FIELD_MAP = {
    "title": "title",
    "author": "authors",
    "publisher": "publisher",
    "year": "year",
    "isbn": "isbn",
    "filename": "filename",
    "description": "description",
}


def _build_search_fields(**params: str | None) -> dict:
    """Собирает ``{поле индекса: значение}`` из непустых параметров поиска.

    Пустые параметры игнорируются; непустые объединяются логическим И на уровне
    запроса OpenSearch (см. ``search.build_search_body``).
    """
    fields: dict = {}
    for param, value in params.items():
        if value:
            fields[_SEARCH_FIELD_MAP[param]] = value
    return fields


def _iter_s3_chunks(body, chunk_size: int = 64 * 1024):
    """Читает S3 StreamingBody частями (синхронный генератор для StreamingResponse)."""
    while True:
        chunk = body.read(chunk_size)
        if not chunk:
            break
        yield chunk


def _content_disposition(filename: str) -> str:
    """Заголовок Content-Disposition: ASCII-fallback + UTF-8 имя файла (RFC 5987)."""
    ascii_fallback = filename.encode("ascii", "ignore").decode() or "book"
    return f"attachment; filename=\"{ascii_fallback}\"; filename*=UTF-8''{quote(filename)}"
