"""Поиск книг через OpenSearch (индекс book-catalog `homelib`).

Поиск по всем полям (название, авторы, ISBN, издательство, год) одним
multi_match-запросом; пустой запрос — список книг без фильтра (match_all).
Клиент opensearch-py синхронный, поэтому вызов обёрнут в ``asyncio.to_thread``
(тот же приём, что в book-catalog).
"""

import asyncio
import logging

logger = logging.getLogger(__name__)

# Поля индекса, по которым ведётся полнотекстовый поиск
_SEARCH_FIELDS = ["title", "authors", "isbn", "publisher", "year"]


class BookSearch:
    """Поиск и выдача списка книг из индекса OpenSearch."""

    def __init__(self, client, index: str):
        self._client = client
        self._index = index

    async def search(self, query: str | None = None, *, limit: int = 20, offset: int = 0) -> list[dict]:
        """Возвращает список книг (``_source``) по запросу или весь список при пустом ``query``."""
        body = build_search_body(query, limit=limit, offset=offset)
        result = await asyncio.to_thread(self._client.search, index=self._index, body=body)
        return [hit["_source"] for hit in result["hits"]["hits"]]

    async def ping(self) -> bool:
        """OpenSearch доступен: сервер отвечает (ping возвращает bool)."""
        try:
            return bool(await asyncio.to_thread(self._client.ping))
        except Exception:  # noqa: BLE001 — недоступность OpenSearch = not ready
            return False


def build_search_body(query: str | None, *, limit: int, offset: int) -> dict:
    """Собирает тело запроса: multi_match по полям или match_all при пустом запросе."""
    if query:
        clause = {"multi_match": {"query": query, "fields": _SEARCH_FIELDS}}
    else:
        clause = {"match_all": {}}
    return {"query": clause, "size": limit, "from": offset}
