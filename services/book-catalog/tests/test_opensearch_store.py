"""Тесты хранилища OpenSearch с фейковым sync-клиентом (без реального OpenSearch)."""

import pytest

from book_catalog.opensearch_store import (
    INDEX_MAPPINGS,
    INDEX_SETTINGS,
    OpenSearchStore,
    build_search_body,
)


class FakeIndices:
    """Фейк.indices: exists/create с записью вызовов."""

    def __init__(self, owner):
        self._owner = owner

    def exists(self, index):
        return self._owner.index_exists

    def create(self, index, body):
        self._owner.created = {"index": index, "body": body}
        self._owner.index_exists = True


class FakeOpenSearchClient:
    """Фейк sync-клиента opensearchpy: записывает вызовы, хранит документы."""

    def __init__(self, *, index_exists: bool = False, fail_ping: bool = False):
        self.indices = FakeIndices(self)
        self.index_exists = index_exists
        self.fail_ping = fail_ping
        self.created = None
        self.indexed: list[dict] = []
        self.searches: list[dict] = []
        self.docs: dict = {}
        self.closed = False

    def index(self, index, body, id):
        self.indexed.append({"index": index, "id": id, "body": body})
        self.docs[id] = body

    def search(self, index, body):
        self.searches.append({"index": index, "body": body})
        sources = list(self.docs.values())[: body.get("size", 10)]
        return {"hits": {"hits": [{"_source": source} for source in sources]}}

    def close(self):
        self.closed = True


# --- ensure_index -----------------------------------------------------------


@pytest.mark.asyncio
async def test_ensure_index_creates_when_missing() -> None:
    """Индекса нет — создаётся с маппингом и настройками."""
    client = FakeOpenSearchClient(index_exists=False)
    store = OpenSearchStore(client, "homelib")

    await store.ensure_index()

    assert client.created == {
        "index": "homelib",
        "body": {"mappings": INDEX_MAPPINGS, "settings": INDEX_SETTINGS},
    }


@pytest.mark.asyncio
async def test_ensure_index_is_idempotent() -> None:
    """Индекс уже есть — создание не повторяется."""
    client = FakeOpenSearchClient(index_exists=True)
    store = OpenSearchStore(client, "homelib")

    await store.ensure_index()

    assert client.created is None


# --- index_book -------------------------------------------------------------


@pytest.mark.asyncio
async def test_index_book_uses_sha256_as_id() -> None:
    """Документ индексируется с _id = sha256 (дедупликация)."""
    client = FakeOpenSearchClient()
    store = OpenSearchStore(client, "homelib")
    doc = {"sha256": "a" * 64, "title": "Book", "isbn": "9780306406157"}

    await store.index_book(doc)

    assert client.indexed == [{"index": "homelib", "id": "a" * 64, "body": doc}]


# --- search -----------------------------------------------------------------


@pytest.mark.asyncio
async def test_search_returns_sources() -> None:
    """Поиск возвращает _source найденных документов."""
    client = FakeOpenSearchClient()
    client.docs["a" * 64] = {"sha256": "a" * 64, "title": "Book"}
    store = OpenSearchStore(client, "homelib")

    results = await store.search(title="Book", limit=5)

    assert results == [{"sha256": "a" * 64, "title": "Book"}]
    assert client.searches[0]["body"]["size"] == 5


@pytest.mark.asyncio
async def test_search_builds_bool_query() -> None:
    """Указанные поля превращаются в must-клаузы (match/term)."""
    client = FakeOpenSearchClient()
    store = OpenSearchStore(client, "homelib")

    await store.search(title="Dune", author="Herbert", isbn="9780306406157", year="1965")

    must = client.searches[0]["body"]["query"]["bool"]["must"]
    assert {"match": {"title": "Dune"}} in must
    assert {"match": {"authors": "Herbert"}} in must
    assert {"term": {"isbn": "9780306406157"}} in must
    assert {"term": {"year": "1965"}} in must


# --- ping / close -----------------------------------------------------------


@pytest.mark.asyncio
async def test_ping_true_when_reachable() -> None:
    """ping: сервер отвечает (exists без исключения) — доступен."""
    assert await OpenSearchStore(FakeOpenSearchClient(), "homelib").ping() is True


@pytest.mark.asyncio
async def test_ping_false_when_unavailable() -> None:
    """ping: ошибка соединения — недоступен."""

    class FailingClient(FakeOpenSearchClient):
        class _Indices:
            def exists(self, index):
                raise ConnectionError("opensearch down")

        def __init__(self):
            super().__init__()
            self.indices = self._Indices()

    assert await OpenSearchStore(FailingClient(), "homelib").ping() is False


@pytest.mark.asyncio
async def test_close_closes_client() -> None:
    """close закрывает клиент."""
    client = FakeOpenSearchClient()
    await OpenSearchStore(client, "homelib").close()
    assert client.closed is True


# --- build_search_body (чистая функция) -------------------------------------


def test_build_search_body_empty_is_match_all() -> None:
    """Без полей — match_all."""
    body = build_search_body(
        title=None, author=None, isbn=None, publisher=None, year=None, limit=20
    )
    assert body == {"query": {"match_all": {}}, "size": 20}


def test_build_search_body_text_vs_keyword() -> None:
    """title/author/publisher — match, isbn/year — term."""
    body = build_search_body(
        title="Dune", author="Herbert", isbn="978", publisher="Ace", year="1965", limit=7
    )
    must = body["query"]["bool"]["must"]
    assert {"match": {"title": "Dune"}} in must
    assert {"match": {"authors": "Herbert"}} in must
    assert {"match": {"publisher": "Ace"}} in must
    assert {"term": {"isbn": "978"}} in must
    assert {"term": {"year": "1965"}} in must
    assert body["size"] == 7
