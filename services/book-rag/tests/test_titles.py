"""Тесты резолва названий через OpenSearch с фейковым клиентом."""

import pytest

from book_rag.titles import TitleResolver


class FakeOpenSearch:
    """Фейковый sync-клиент OpenSearch: записывает вызовы, отдаёт заданные хиты."""

    def __init__(self, hits=None, fail: bool = False):
        self._hits = hits or []
        self._fail = fail
        self.calls: list[dict] = []

    def search(self, index, body):
        self.calls.append({"index": index, "body": body})
        if self._fail:
            raise ConnectionError("opensearch down")
        return {"hits": {"hits": [{"_source": hit} for hit in self._hits]}}


@pytest.mark.asyncio
async def test_resolve_returns_titles() -> None:
    """sha256 -> title по найденным в индексе книгам."""
    client = FakeOpenSearch(
        hits=[{"sha256": "a" * 64, "title": "Dune"}, {"sha256": "b" * 64, "title": "Foundation"}]
    )
    resolver = TitleResolver(client, "homelib")

    titles = await resolver.resolve(["a" * 64, "b" * 64])

    assert titles == {"a" * 64: "Dune", "b" * 64: "Foundation"}
    assert client.calls[0]["index"] == "homelib"
    assert client.calls[0]["body"]["query"] == {"terms": {"sha256": ["a" * 64, "b" * 64]}}


@pytest.mark.asyncio
async def test_resolve_empty_input() -> None:
    """Пустой список sha256 — пустая карта, запрос не выполняется."""
    client = FakeOpenSearch()
    resolver = TitleResolver(client, "homelib")

    assert await resolver.resolve([]) == {}
    assert client.calls == []


@pytest.mark.asyncio
async def test_resolve_missing_book_absent() -> None:
    """Книги, нет в индексе, в карте нет (вызывающий подставит title=None)."""
    client = FakeOpenSearch(hits=[{"sha256": "a" * 64, "title": "Dune"}])
    resolver = TitleResolver(client, "homelib")

    titles = await resolver.resolve(["a" * 64, "c" * 64])

    assert titles == {"a" * 64: "Dune"}  # "c"*64 отсутствует


@pytest.mark.asyncio
async def test_resolve_opensearch_down_returns_empty() -> None:
    """Недоступность OpenSearch — best-effort: пустая карта, без исключения."""
    client = FakeOpenSearch(fail=True)
    resolver = TitleResolver(client, "homelib")

    assert await resolver.resolve(["a" * 64]) == {}
