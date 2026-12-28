"""Поиск чанков книг в векторной базе Qdrant.

Коллекция ``homelib`` (1024 измерения, Cosine) создаётся сервисом book-indexer;
book-search только читает её. Поиск — метод ``query_points`` по вектору запроса
с загрузкой payload (``text``, ``sha256``, ``markdown_s3_key``) и вектора чанка
(``with_vectors=True``): вектор чанка входит в ответ API поиска.

Порог сходства не вводится: возвращаются ``top_k`` ближайших чанков как есть —
решение о релевантности принимает внешний LLM-пайплайн.
"""

import logging
from dataclasses import dataclass

from qdrant_client import AsyncQdrantClient

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ChunkResult:
    """Один результат поиска: вектор и текст чанка со ссылкой на книгу."""

    vector: list[float]
    text: str
    sha256: str
    markdown_s3_key: str


class QdrantSearchStore:
    """Чтение чанков книг из коллекции Qdrant."""

    def __init__(self, client: AsyncQdrantClient, collection: str):
        self._client = client
        self._collection = collection

    async def collection_exists(self) -> bool:
        """Коллекция существует в Qdrant."""
        return await self._client.collection_exists(self._collection)

    async def ping(self) -> bool:
        """Qdrant доступен: сервер отвечает на запрос списка коллекций."""
        try:
            await self._client.get_collections()
            return True
        except Exception:  # noqa: BLE001 — недоступность Qdrant = not ready
            return False

    async def search(self, query_vector: list[float], top_k: int) -> list[ChunkResult]:
        """Ищет до ``top_k`` ближайших чанков; возвращает их в порядке убывания сходства."""
        result = await self._client.query_points(
            self._collection,
            query=query_vector,
            limit=top_k,
            with_payload=True,
            with_vectors=True,
        )
        return [
            ChunkResult(
                vector=_extract_vector(point.vector),
                text=point.payload.get("text", ""),
                sha256=point.payload.get("sha256", ""),
                markdown_s3_key=point.payload.get("markdown_s3_key", ""),
            )
            for point in result.points
        ]

    async def close(self) -> None:
        """Закрывает соединение с Qdrant."""
        await self._client.close()


def _extract_vector(vector) -> list[float]:
    """Достаёт вектор чанка: безымянный вектор — список, именованный — первое значение."""
    if isinstance(vector, dict):
        return next(iter(vector.values()))
    return vector
