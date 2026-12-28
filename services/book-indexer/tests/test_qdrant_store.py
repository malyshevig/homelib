"""Тесты Qdrant-хранилища с фейковым клиентом (без реального Qdrant)."""

import pytest
from qdrant_client.models import Distance

from book_indexer.qdrant_store import VECTOR_SIZE, QdrantStore


class FakeQdrantClient:
    """Фейковый AsyncQdrantClient: записывает вызовы, коллекцию можно задать."""

    def __init__(self, *, collection_exists: bool = True, fail_ping: bool = False):
        self._exists = collection_exists
        self._fail_ping = fail_ping
        self.created: list[dict] = []
        self.deleted: list[dict] = []
        self.upserted: list[dict] = []

    async def collection_exists(self, collection_name: str) -> bool:
        return self._exists

    async def create_collection(self, collection_name: str, *, vectors_config) -> None:
        self.created.append(
            {
                "name": collection_name,
                "size": vectors_config.size,
                "distance": vectors_config.distance,
            }
        )
        self._exists = True

    async def get_collections(self) -> None:
        if self._fail_ping:
            raise ConnectionError("Qdrant недоступен")

    async def delete(self, collection_name: str, *, points_selector) -> None:
        self.deleted.append({"collection": collection_name, "selector": points_selector})

    async def upsert(self, collection_name: str, *, points) -> None:
        self.upserted.append({"collection": collection_name, "points": points})


@pytest.mark.asyncio
async def test_ensure_collection_creates_when_missing() -> None:
    """Коллекции нет — создаётся с параметрами 1024/Cosine."""
    client = FakeQdrantClient(collection_exists=False)
    store = QdrantStore(client, "homelib")

    await store.ensure_collection()

    assert client.created == [
        {"name": "homelib", "size": VECTOR_SIZE, "distance": Distance.COSINE}
    ]


@pytest.mark.asyncio
async def test_ensure_collection_is_idempotent() -> None:
    """Коллекция уже есть — создание не повторяется."""
    client = FakeQdrantClient(collection_exists=True)
    store = QdrantStore(client, "homelib")

    await store.ensure_collection()

    assert client.created == []


@pytest.mark.asyncio
async def test_delete_by_sha256_uses_filter() -> None:
    """Удаление старых чанков идёт по фильтру sha256."""
    client = FakeQdrantClient()
    store = QdrantStore(client, "homelib")

    await store.delete_by_sha256("a" * 64)

    assert len(client.deleted) == 1
    call = client.deleted[0]
    assert call["collection"] == "homelib"
    condition = call["selector"].filter.must[0]
    assert condition.key == "sha256"
    assert condition.match.value == "a" * 64


@pytest.mark.asyncio
async def test_upsert_chunks_writes_payload() -> None:
    """Точки содержат эмбеддинги и payload: sha256, text, chunk_index, ключ."""
    client = FakeQdrantClient()
    store = QdrantStore(client, "homelib")

    count = await store.upsert_chunks(
        sha256="b" * 64,
        markdown_s3_key="markdown/b.md",
        chunks=["первый чанк", "второй чанк"],
        vectors=[[0.1] * VECTOR_SIZE, [0.2] * VECTOR_SIZE],
    )

    assert count == 2
    points = client.upserted[0]["points"]
    assert len(points) == 2
    assert [point.payload["chunk_index"] for point in points] == [0, 1]
    assert [point.payload["text"] for point in points] == ["первый чанк", "второй чанк"]
    assert all(point.payload["sha256"] == "b" * 64 for point in points)
    assert all(point.payload["markdown_s3_key"] == "markdown/b.md" for point in points)
    assert points[0].vector == [0.1] * VECTOR_SIZE
    # ID точек — уникальные UUID (детерминированность не требуется)
    assert points[0].id != points[1].id


@pytest.mark.asyncio
async def test_upsert_chunks_rejects_mismatched_lengths() -> None:
    """Несовпадение числа чанков и эмбеддингов — ошибка."""
    client = FakeQdrantClient()
    store = QdrantStore(client, "homelib")

    with pytest.raises(ValueError):
        await store.upsert_chunks(
            sha256="c" * 64,
            markdown_s3_key="markdown/c.md",
            chunks=["чанк"],
            vectors=[],
        )


@pytest.mark.asyncio
async def test_ping() -> None:
    """ping: сервер отвечает — доступен; ошибка соединения — нет."""
    assert await QdrantStore(FakeQdrantClient(), "homelib").ping() is True
    unavailable = QdrantStore(FakeQdrantClient(fail_ping=True), "homelib")
    assert await unavailable.ping() is False


@pytest.mark.asyncio
async def test_close_closes_client() -> None:
    """close закрывает клиент Qdrant."""

    class ClosableClient(FakeQdrantClient):
        def __init__(self):
            super().__init__()
            self.closed = False

        async def close(self):
            self.closed = True

    client = ClosableClient()
    await QdrantStore(client, "homelib").close()
    assert client.closed
