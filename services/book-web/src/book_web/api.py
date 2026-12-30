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
    checks,
) -> FastAPI:
    """Создаёт FastAPI-приложение с API и health-эндпоинтами.

    ``search`` — BookSearch (OpenSearch), ``metadata_db`` — BookMetadataDB,
    ``cards_client`` — BookCardsClient, ``first_page`` — FirstPageRenderer,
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

    return app
