"""REST API сервиса book-catalog: поиск книг и health-эндпоинты.

``POST /search`` принимает необязательные поля-фильтры (``title``, ``author``,
``isbn``, ``publisher``, ``year``) и ``limit``; строит bool-запрос в OpenSearch
и возвращает список найденных книг. Некорректный ``limit`` → 422 (валидация
pydantic). Сбой OpenSearch при поиске → 503: процесс не падает, последующие
запросы обслуживаются.
"""

from typing import Mapping

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from book_catalog.health import HealthCheck, add_health_routes

# Максимум результатов за один запрос — защита OpenSearch от гигантских выборок
_MAX_LIMIT = 100


class SearchRequest(BaseModel):
    """Тело запроса поиска: необязательные поля-фильтры и лимит выдачи."""

    title: str | None = None
    author: str | None = None
    isbn: str | None = None
    publisher: str | None = None
    year: str | None = None
    limit: int = Field(default=20, ge=1, le=_MAX_LIMIT)


class BookResult(BaseModel):
    """Книга в ответе поиска: библиографические поля и ссылка на книгу."""

    sha256: str
    isbn: str
    title: str | None = None
    authors: list | None = None
    publisher: str | None = None
    year: str | None = None
    markdown_s3_key: str | None = None


def create_app(store, checks: Mapping[str, HealthCheck]) -> FastAPI:
    """Создаёт FastAPI-приложение с поиском и health-эндпоинтами.

    ``store`` — хранилище OpenSearch (``OpenSearchStore``), ``checks`` —
    именованные асинхронные проверки готовности (OpenSearch, RabbitMQ).
    """
    app = FastAPI(title="book-catalog")
    add_health_routes(app, checks)

    @app.post("/search", response_model=list[BookResult])
    async def search(request: SearchRequest) -> list[dict]:
        try:
            return await store.search(
                title=request.title,
                author=request.author,
                isbn=request.isbn,
                publisher=request.publisher,
                year=request.year,
                limit=request.limit,
            )
        except Exception as exc:  # noqa: BLE001 — сбой OpenSearch = 503
            raise HTTPException(
                status_code=503, detail=f"OpenSearch недоступен: {exc}"
            ) from exc

    return app
