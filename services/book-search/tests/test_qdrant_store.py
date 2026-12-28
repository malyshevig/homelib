"""Тесты поиска в Qdrant с фейковым клиентом (без реального Qdrant)."""

import pytest
from qdrant_client.models import ScoredPoint

from book_search.qdrant_store import QdrantSearchStore


class FakeQueryResponse:
    """Фейк ответа query_points: только список точек."""

    def __init__(self, points):
        self.points = points


class FakeQdrantClient:
    """Фейковый AsyncQdrantClient: записывает вызовы, точки настраиваются."""

    def __init__(self, *, points=None, exists: bool = True, fail_ping: bool = False):
        self._points = points or []
        self._exists = exists
        self._fail_ping = fail_ping
        self.queries: list[dict] = []

    async def collection_exists(self, collection_name: str) -> bool:
        return self._exists

    async def get_collections(self):
        if self._fail_ping:
            raise ConnectionError("Qdrant недоступен")

    async def query_points(self, collection_name, query, limit, with_payload, with_vectors, **kwargs):
        self.queries.append(
            {
                "collection": collection_name,
                "query": query,
                "limit": limit,
                "with_payload": with_payload,
                "with_vectors": with_vectors,
            }
        )
        return FakeQueryResponse(self._points)

    async def close(self):
        pass


def _point(vector, text, sha256, key, score=0.9) -> ScoredPoint:
    """Реальная точка Qdrant с payload чанка."""
    return ScoredPoint(
        id=1,
        version=0,
        score=score,
        payload={"text": text, "sha256": sha256, "markdown_s3_key": key},
        vector=vector,
    )


@pytest.mark.asyncio
async def test_search_returns_chunk_results() -> None:
    """Поиск возвращает чанки с вектором, текстом и ссылкой на книгу."""
    client = FakeQdrantClient(
        points=[
            _point([0.1, 0.2], "чанк один", "a" * 64, "markdown/a.md"),
            _point([0.3, 0.4], "чанк два", "a" * 64, "markdown/a.md", score=0.8),
        ]
    )
    store = QdrantSearchStore(client, "homelib")

    results = await store.search([0.5, 0.6], top_k=5)

    assert len(results) == 2
    assert results[0].vector == [0.1, 0.2]
    assert results[0].text == "чанк один"
    assert results[0].sha256 == "a" * 64
    assert results[0].markdown_s3_key == "markdown/a.md"
    # Вызов query_points с нужными параметрами
    assert client.queries[0] == {
        "collection": "homelib",
        "query": [0.5, 0.6],
        "limit": 5,
        "with_payload": True,
        "with_vectors": True,
    }


@pytest.mark.asyncio
async def test_search_fewer_results_than_top_k() -> None:
    """Если чанков меньше top_k — возвращаются все найденные."""
    client = FakeQdrantClient(points=[_point([0.1], "единственный", "b" * 64, "markdown/b.md")])
    store = QdrantSearchStore(client, "homelib")

    results = await store.search([0.5], top_k=10)

    assert len(results) == 1


@pytest.mark.asyncio
async def test_search_extracts_named_vector() -> None:
    """Именованный вектор точки достаётся как список значений."""
    client = FakeQdrantClient(
        points=[_point({"": [0.7, 0.8]}, "чанк", "c" * 64, "markdown/c.md")]
    )
    store = QdrantSearchStore(client, "homelib")

    results = await store.search([0.5], top_k=1)

    assert results[0].vector == [0.7, 0.8]


@pytest.mark.asyncio
async def test_collection_exists() -> None:
    """collection_exists отдаёт состояние коллекции."""
    assert await QdrantSearchStore(FakeQdrantClient(exists=True), "homelib").collection_exists() is True
    assert await QdrantSearchStore(FakeQdrantClient(exists=False), "homelib").collection_exists() is False


@pytest.mark.asyncio
async def test_ping() -> None:
    """ping: сервер отвечает — доступен; ошибка соединения — нет."""
    assert await QdrantSearchStore(FakeQdrantClient(), "homelib").ping() is True
    unavailable = QdrantSearchStore(FakeQdrantClient(fail_ping=True), "homelib")
    assert await unavailable.ping() is False
