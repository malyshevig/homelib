"""Тесты поиска книг через OpenSearch с фейковым клиентом."""

import pytest

from book_web.search import BookSearch, build_search_body


class FakeOpenSearch:
    """Фейковый sync-клиент OpenSearch: записывает вызовы, отдаёт заданные хиты."""

    def __init__(self, hits=None, ping_ok=True):
        self._hits = hits or []
        self._ping_ok = ping_ok
        self.calls: list[dict] = []

    def search(self, index, body):
        self.calls.append({"index": index, "body": body})
        return {"hits": {"hits": [{"_source": hit} for hit in self._hits]}}

    def ping(self):
        # opensearchpy.ping() возвращает bool (не бросает при недоступности)
        return self._ping_ok


# --- build_search_body (чистая функция) -------------------------------------


def test_build_search_body_with_query_uses_multi_match() -> None:
    """С запросом — multi_match по всем полям."""
    body = build_search_body("dune", limit=10, offset=0)
    assert body["query"] == {"multi_match": {"query": "dune", "fields": ["title", "authors", "isbn", "publisher", "year"]}}
    assert body["size"] == 10
    assert body["from"] == 0


def test_build_search_body_empty_query_is_match_all() -> None:
    """Без запроса — match_all (список без фильтра)."""
    body = build_search_body(None, limit=20, offset=0)
    assert body["query"] == {"match_all": {}}
    assert body["size"] == 20


def test_build_search_body_offset() -> None:
    """Смещение передаётся в `from`."""
    body = build_search_body(None, limit=5, offset=10)
    assert body["from"] == 10


# --- BookSearch -------------------------------------------------------------


@pytest.mark.asyncio
async def test_search_returns_sources() -> None:
    """Поиск возвращает _source найденных книг."""
    client = FakeOpenSearch(hits=[{"sha256": "a" * 64, "title": "Dune"}])
    search = BookSearch(client, "homelib")

    results = await search.search("dune", limit=5)

    assert results == [{"sha256": "a" * 64, "title": "Dune"}]
    assert client.calls[0]["index"] == "homelib"
    assert client.calls[0]["body"]["size"] == 5


@pytest.mark.asyncio
async def test_search_empty_query_lists_all() -> None:
    """Пустой запрос — список без фильтра (match_all)."""
    client = FakeOpenSearch(hits=[{"sha256": "a" * 64}])
    search = BookSearch(client, "homelib")

    await search.search(None, limit=20)

    assert client.calls[0]["body"]["query"] == {"match_all": {}}


@pytest.mark.asyncio
async def test_ping() -> None:
    """ping: сервер отвечает — доступен; ошибка — нет."""
    assert await BookSearch(FakeOpenSearch(), "homelib").ping() is True
    assert await BookSearch(FakeOpenSearch(ping_ok=False), "homelib").ping() is False
