"""Хранилище чанков книг в векторной базе Qdrant.

Коллекция ``homelib`` (1024 измерения, Cosine — размерность bge-m3) создаётся
идемпотентно при старте, если её нет. Точка чанка: id — UUID, вектор —
эмбеддинг, payload: ``sha256`` (ссылка на карточку книги), ``text`` (чанк),
``chunk_index`` (порядковый номер), ``markdown_s3_key``.

Перед записью книги её старые чанки удаляются по фильтру ``sha256`` — это
обеспечивает идемпотентность повторной обработки (число чанков между версиями
книги может меняться, дубликаты исключаются).
"""

import logging
import uuid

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

logger = logging.getLogger(__name__)

# Размерность эмбеддингов bge-m3
VECTOR_SIZE = 1024


class QdrantStore:
    """Запись и удаление чанков книг в коллекции Qdrant."""

    def __init__(self, client: AsyncQdrantClient, collection: str):
        self._client = client
        self._collection = collection

    async def ensure_collection(self) -> None:
        """Идемпотентно создаёт коллекцию (1024, Cosine), если её нет."""
        if await self._client.collection_exists(self._collection):
            return
        await self._client.create_collection(
            self._collection,
            vectors_config=VectorParams(size=VECTOR_SIZE, distance=Distance.COSINE),
        )
        logger.info("Коллекция %r создана", self._collection)

    async def ping(self) -> bool:
        """Qdrant доступен: сервер отвечает на запрос списка коллекций."""
        try:
            await self._client.get_collections()
            return True
        except Exception:  # noqa: BLE001 — недоступность Qdrant = not ready
            return False

    async def close(self) -> None:
        """Закрывает соединение с Qdrant."""
        await self._client.close()

    async def delete_by_sha256(self, sha256: str) -> None:
        """Удаляет все чанки книги с заданным sha256."""
        await self._client.delete(
            self._collection,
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

    async def upsert_chunks(
        self,
        *,
        sha256: str,
        markdown_s3_key: str,
        chunks: list[str],
        vectors: list[list[float]],
    ) -> int:
        """Записывает чанки книги с эмбеддингами; возвращает число точек."""
        if len(chunks) != len(vectors):
            raise ValueError("Число чанков и эмбеддингов не совпадает")
        points = [
            PointStruct(
                id=str(uuid.uuid4()),
                vector=vector,
                payload={
                    "sha256": sha256,
                    "text": text,
                    "chunk_index": index,
                    "markdown_s3_key": markdown_s3_key,
                },
            )
            for index, (text, vector) in enumerate(zip(chunks, vectors))
        ]
        await self._client.upsert(self._collection, points=points)
        return len(points)
