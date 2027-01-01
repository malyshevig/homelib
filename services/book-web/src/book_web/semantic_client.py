"""HTTP-клиент сервиса book-search: семантический поиск по смыслу.

Вызывает ``POST /search`` сервиса book-search (Qdrant + эмбеддинги): сервис
сам строит эмбеддинг запроса и ищет похожие фрагменты Markdown. Сетевые сбои
и unexpected-коды приводятся к ``SemanticSearchError``.
"""

from typing import Any

import httpx

# Базовый таймаут обращения к сервису поиска, секунд (эмбеддинг + Qdrant)
DEFAULT_TIMEOUT = 30.0


class SemanticSearchError(Exception):
    """Ошибка обращения к сервису семантического поиска."""


class SemanticSearchClient:
    """Асинхронный клиент REST API семантического поиска (book-search)."""

    def __init__(self, base_url: str, http_client: httpx.AsyncClient | None = None):
        self._base_url = base_url.rstrip("/")
        self._client = http_client or httpx.AsyncClient(timeout=DEFAULT_TIMEOUT)

    async def search(self, query: str, top_k: int = 10) -> list[dict[str, Any]]:
        """Семантический поиск по тексту; список фрагментов со ссылкой на книгу.

        Каждый элемент — ``{vector, text, sha256, markdown_s3_key}`` (вектор
        отдаётся сервисом поиска; вызывающий может отбросить его).
        """
        response = await self._client.post(
            f"{self._base_url}/search", json={"query": query, "top_k": top_k}
        )
        if response.status_code != 200:
            raise SemanticSearchError(f"POST /search вернул код {response.status_code}")
        return response.json()

    async def aclose(self) -> None:
        """Закрывает underlying HTTP-клиент."""
        await self._client.aclose()
