"""Хранилище каталога книг в OpenSearch.

Индекс каталога (по умолчанию ``homelib``) создаётся идемпотентно при старте,
если его нет: маппинг — ``text`` для названия, авторов и издательства (полный
текст), ``keyword`` для ISBN, года и ссылок (точное совпадение). Документ книги:
``_id = sha256``, поэтому повторная индексация той же книги заменяет документ
(дедупликация без дубликатов).

Клиент ``opensearch-py`` синхронный, поэтому вызовы обёрнуты в
``asyncio.to_thread`` — тот же приём, что для boto3 в book-indexer: event loop
асинхронного сервиса не блокируется.
"""

import asyncio
import logging

logger = logging.getLogger(__name__)

# Маппинг индекса каталога: text — полнотекстовый поиск, keyword — точный.
# filename анализируется отдельным анализатором: стандартный не разбивает имя
# файла по подчёркиваниям/точкам, и поиск по части имени («MQL5») не работал.
INDEX_MAPPINGS = {
    "properties": {
        "sha256": {"type": "keyword"},
        "title": {"type": "text"},
        "authors": {"type": "text"},
        "isbn": {"type": "keyword"},
        "publisher": {"type": "text"},
        "year": {"type": "keyword"},
        "markdown_s3_key": {"type": "keyword"},
        "filename": {"type": "text", "analyzer": "filename_analyzer"},
        "description": {"type": "text"},
    }
}
INDEX_SETTINGS = {
    "number_of_shards": 1,
    "number_of_replicas": 0,
    "analysis": {
        "tokenizer": {
            # Разбивает имя файла по подчёркиваниям, точкам и пробелам
            "filename_tokenizer": {"type": "pattern", "pattern": "[_.\\s]+"}
        },
        "analyzer": {
            "filename_analyzer": {
                "type": "custom",
                "tokenizer": "filename_tokenizer",
                "filter": ["lowercase"],
            }
        },
    },
}


class OpenSearchStore:
    """Индексация и поиск книг в индексе OpenSearch."""

    def __init__(self, client, index: str):
        self._client = client
        self._index = index

    async def ensure_index(self) -> None:
        """Идемпотентно создаёт индекс с маппингом, если его нет."""
        if await asyncio.to_thread(self._client.indices.exists, index=self._index):
            return
        await asyncio.to_thread(
            self._client.indices.create,
            index=self._index,
            body={"mappings": INDEX_MAPPINGS, "settings": INDEX_SETTINGS},
        )
        logger.info("Индекс %r создан", self._index)

    async def index_book(self, document: dict) -> None:
        """Индексирует документ книги; ``_id = sha256`` (дедупликация)."""
        await asyncio.to_thread(
            self._client.index,
            index=self._index,
            id=document["sha256"],
            body=document,
        )

    async def search(
        self,
        *,
        title: str | None = None,
        author: str | None = None,
        isbn: str | None = None,
        publisher: str | None = None,
        year: str | None = None,
        limit: int = 20,
    ) -> list[dict]:
        """Bool-запрос по указанным полям (AND); возвращает ``_source`` книг."""
        body = build_search_body(
            title=title, author=author, isbn=isbn, publisher=publisher, year=year, limit=limit
        )
        result = await asyncio.to_thread(
            self._client.search, index=self._index, body=body
        )
        return [hit["_source"] for hit in result["hits"]["hits"]]

    async def ping(self) -> bool:
        """OpenSearch доступен: сервер отвечает на разрешённую операцию.

        Используется ``indices.exists`` (а не ``ping``/``GET /``): у сервисного
        пользователя могут не быть cluster-monitor прав, а права на индекс есть.
        """
        try:
            await asyncio.to_thread(self._client.indices.exists, index=self._index)
            return True
        except Exception:  # noqa: BLE001 — недоступность OpenSearch = not ready
            return False

    async def close(self) -> None:
        """Закрывает соединение с OpenSearch."""
        await asyncio.to_thread(self._client.close)


def build_search_body(
    *,
    title: str | None,
    author: str | None,
    isbn: str | None,
    publisher: str | None,
    year: str | None,
    limit: int,
) -> dict:
    """Собирает тело bool-запроса: ``must``-клаузы только по указанным полям.

    ``title``/``author``/``publisher`` — ``match`` (анализованный текст),
    ``isbn``/``year`` — ``term`` (точное совпадение по keyword). Без полей —
    ``match_all``.
    """
    must: list[dict] = []
    if title:
        must.append({"match": {"title": title}})
    if author:
        must.append({"match": {"authors": author}})
    if isbn:
        must.append({"term": {"isbn": isbn}})
    if publisher:
        must.append({"match": {"publisher": publisher}})
    if year:
        must.append({"term": {"year": year}})
    query = {"bool": {"must": must}} if must else {"match_all": {}}
    return {"query": query, "size": limit}
