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

    async def search(
        self, query: str | None = None, *, fields: dict | None = None, limit: int = 20, offset: int = 0
    ) -> list[dict]:
        """Возвращает список книг (``_source``) по запросу/полям или весь список при пустых."""
        body = build_search_body(query, fields=fields, limit=limit, offset=offset)
        result = await asyncio.to_thread(self._client.search, index=self._index, body=body)
        return [hit["_source"] for hit in result["hits"]["hits"]]

    async def ping(self) -> bool:
        """OpenSearch доступен: сервер отвечает (ping возвращает bool)."""
        try:
            return bool(await asyncio.to_thread(self._client.ping))
        except Exception:  # noqa: BLE001 — недоступность OpenSearch = not ready
            return False


def build_search_body(
    query: str | None = None, *, fields: dict | None = None, limit: int, offset: int
) -> dict:
    """Собирает тело запроса OpenSearch.

    ``fields`` — словарь «поле индекса → значение» для поиска по отдельным
    полям; непустые значения объединяются логическим И (``bool.must``).
    ``query`` — старый полнотекстовый multi_match по всем полям (совместимость).
    Ни того, ни другого — ``match_all`` (список без фильтра).
    """
    must: list[dict] = []
    for field, value in (fields or {}).items():
        if value:
            must.append({"match": {field: value}})
    if query:
        must.append({"multi_match": {"query": query, "fields": _SEARCH_FIELDS}})
    if not must:
        clause: dict = {"match_all": {}}
    elif len(must) == 1:
        clause = must[0]
    else:
        clause = {"bool": {"must": must}}
    return {"query": clause, "size": limit, "from": offset}
