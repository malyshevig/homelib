"""REST API сервиса book-web: поиск книг, авторы, издательства, карточка, первая страница.

Источники: поиск книг — OpenSearch; авторы/издательства/карточка — PostgreSQL
book-metadata; s3_key/mime_type и рендер первой страницы — book-cards + S3 +
PyMuPDF. Ошибки источников приводятся к 5xx (процесс не падает); отсутствующая
книга — 404. Для не-PDF первая страница — заглушка (без ошибки).
"""

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import Response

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
) -> FastAPI:
    """Создаёт FastAPI-приложение с API и health-эндпоинтами.

    ``search`` — BookSearch (OpenSearch), ``metadata_db`` — BookMetadataDB,
    ``cards_client`` — BookCardsClient, ``first_page`` — FirstPageRenderer,
    ``markdown_storage`` — MarkdownStorage (проверка markdown в S3),
    ``publisher`` — BookEventPublisher (RabbitMQ),
    ``checks`` — именованные проверки готовности (OpenSearch, S3).
    """
    app = FastAPI(title="book-web")
    add_health_routes(app, checks)

    @app.get("/api/books")
    async def list_books(
        q: str | None = None,
        limit: int = Query(20, ge=1, le=_MAX_LIMIT),
        offset: int = Query(0, ge=0),
    ):
        try:
            return await search.search(q, limit=limit, offset=offset)
        except Exception as exc:  # noqa: BLE001 — сбой OpenSearch = 503
            raise HTTPException(status_code=503, detail=f"OpenSearch недоступен: {exc}") from exc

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
                )
            else:
                await publisher.publish_ingested(
                    sha256=sha256,
                    s3_key=s3_key,
                    mime_type=mime_type,
                    filename=_filename_from_key(s3_key),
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
