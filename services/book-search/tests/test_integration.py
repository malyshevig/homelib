"""Сквозной интеграционный тест book-search на реальных bge-m3/Qdrant.

Тест выполняется только при заданных переменных окружения (``EMBEDDINGS_URL``,
``QDRANT_URL``); иначе пропускается — юнит-тесты не должны зависеть от внешней
инфраструктуры.

Коллекция ``homelib`` создаётся book-indexer; тест не создаёт и не удаляет
коллекцию, а только пишет и убирает свои точки по уникальному ``sha256``.

Сквозной поток:
1. Чанки эмбедятся реальным bge-m3 и пишутся в коллекцию как точки
   (симуляция индексации book-indexer: та же модель, то же пространство).
2. ``POST /search`` через реальный стек API (``create_app`` + TestClient).
3. Сверка: массив чанков с векторами (1024) и ``sha256``; самый релевантный
   чанк запросу — первый.
4. Уборка: точки удаляются по ``sha256``.
"""

import hashlib
import os
import uuid

import httpx
import pytest
from qdrant_client import AsyncQdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    FilterSelector,
    MatchValue,
    PointStruct,
    VectorParams,
)

from book_search.api import create_app
from book_search.embeddings import EmbeddingsClient
from book_search.qdrant_store import QdrantSearchStore

_REQUIRED_ENV = ("EMBEDDINGS_URL", "QDRANT_URL")

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        not all(os.environ.get(name) for name in _REQUIRED_ENV),
        reason="Интеграционный тест требует переменные окружения: "
        + ", ".join(_REQUIRED_ENV),
    ),
]

# Размерность bge-m3 и тестовые чанки с различимой тематикой
_VECTOR_SIZE = 1024
_CHUNKS = [
    "Теория относительности описывает связь между пространством, временем и гравитацией.",
    "Python — высокоуровневый язык программирования, известный своим лаконичным синтаксисом.",
    "Фотосинтез — процесс, при котором растения преобразуют световую энергию в химическую.",
]
# Запрос, семантически ближайший к первому чанку
_QUERY = "теория относительности и гравитация"


async def _index_chunks(embeddings, qdrant_client, collection, sha256, markdown_key):
    """Эмбедит чанки реальным bge-m3 и пишет точки в коллекцию Qdrant."""
    points = []
    for index, text in enumerate(_CHUNKS):
        vector = await embeddings.embed(text)
        points.append(
            PointStruct(
                id=str(uuid.uuid4()),
                vector=vector,
                payload={
                    "text": text,
                    "sha256": sha256,
                    "chunk_index": index,
                    "markdown_s3_key": markdown_key,
                },
            )
        )
    await qdrant_client.upsert(collection, points=points)


async def test_end_to_end_search() -> None:
    """POST /search → массив чанков с векторами и sha256 на реальных bge-m3/Qdrant."""
    embeddings_url = os.environ["EMBEDDINGS_URL"]
    collection = os.environ.get("QDRANT_COLLECTION", "homelib")

    # Уникальный sha256 на каждый прогон — не задеваем данные прошлых прогонов
    sha256 = hashlib.sha256(str(uuid.uuid4()).encode()).hexdigest()
    markdown_key = f"markdown/{sha256}.md"

    embeddings = EmbeddingsClient(embeddings_url, "BAAI/bge-m3")
    qdrant_client = AsyncQdrantClient(url=os.environ["QDRANT_URL"])
    store = QdrantSearchStore(qdrant_client, collection)

    try:
        # Коллекция создаётся book-indexer; на всякий случай ensured
        if not await qdrant_client.collection_exists(collection):
            await qdrant_client.create_collection(
                collection,
                vectors_config=VectorParams(size=_VECTOR_SIZE, distance=Distance.COSINE),
            )

        await _index_chunks(embeddings, qdrant_client, collection, sha256, markdown_key)

        # Поиск через реальный стек API (ASGITransport — в том же event loop,
        # иначе httpx/Qdrant-клиенты, привязанные к циклу теста, не сработают)
        app = create_app(store, embeddings)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            response = await client.post("/search", json={"query": _QUERY, "top_k": 2})

        assert response.status_code == 200
        body = response.json()
        assert isinstance(body, list) and len(body) == 2

        # Каждый элемент: вектор (1024), текст, ссылка на книгу
        for item in body:
            assert len(item["vector"]) == _VECTOR_SIZE
            assert item["text"]
            assert item["sha256"] == sha256
            assert item["markdown_s3_key"] == markdown_key

        # Самый релевантный запросу чанк — первый (теория относительности)
        assert body[0]["text"] == _CHUNKS[0]
    finally:
        # Уборка: точки по sha256, закрытие соединений
        try:
            await qdrant_client.delete(
                collection,
                points_selector=FilterSelector(
                    filter=Filter(
                        must=[
                            FieldCondition(
                                key="sha256", match=MatchValue(value=sha256)
                            )
                        ]
                    )
                ),
            )
        except Exception:  # noqa: BLE001 — уборка не должна ронять тест
            pass
        await embeddings.aclose()
        await qdrant_client.close()
