"""REST API сервиса book-search: эндпоинт поиска и обработка ошибок.

``POST /search`` принимает ``{query, top_k}`` и возвращает JSON-массив чанков:
``[{vector, text, sha256, markdown_s3_key}]``. Валидация тела — pydantic
(``query`` непустой, ``top_k`` целое ``[1, 100]``); нарушение → 422.

Сбой модели после исчерпания попыток → 502, сбой Qdrant → 503: процесс не
падает, последующие запросы обслуживаются (ошибку возвращает FastAPI).
"""

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field, model_validator

from book_search.health import add_health_routes
from book_search.qdrant_store import ChunkResult

# Максимум результатов за один запрос — защита Qdrant от гигантских выборок
_MAX_TOP_K = 100


class SearchRequest(BaseModel):
    """Тело запроса поиска: текст и количество ответов."""

    query: str = Field(min_length=1)
    top_k: int = Field(ge=1, le=_MAX_TOP_K)

    @model_validator(mode="after")
    def _query_not_blank(self) -> "SearchRequest":
        """Запрос из одних пробелов считается пустым."""
        if not self.query.strip():
            raise ValueError("query не может быть пустым")
        return self


class SearchResult(BaseModel):
    """Элемент ответа: вектор и текст чанка со ссылкой на книгу."""

    vector: list[float]
    text: str
    sha256: str
    markdown_s3_key: str


def create_app(store, embeddings) -> FastAPI:
    """Создаёт FastAPI-приложение с эндпоинтом поиска.

    ``store`` — хранилище Qdrant (``QdrantSearchStore``), ``embeddings`` —
    клиент сервиса модели эмбеддингов.
    """
    app = FastAPI(title="book-search")

    async def _qdrant_ready() -> bool:
        """Qdrant готов: сервер отвечает и коллекция существует."""
        return await store.ping() and await store.collection_exists()

    add_health_routes(
        app,
        {
            "model": embeddings.check_available,
            "qdrant": _qdrant_ready,
        },
    )

    @app.post("/search", response_model=list[SearchResult])
    async def search(request: SearchRequest) -> list[ChunkResult]:
        try:
            vector = await embeddings.embed(request.query)
        except Exception as exc:  # noqa: BLE001 — сбой модели = 502
            raise HTTPException(
                status_code=502,
                detail=f"Сервис модели эмбеддингов недоступен: {exc}",
            ) from exc
        try:
            return await store.search(vector, request.top_k)
        except Exception as exc:  # noqa: BLE001 — сбой Qdrant = 503
            raise HTTPException(
                status_code=503, detail=f"Qdrant недоступен: {exc}"
            ) from exc

    return app
