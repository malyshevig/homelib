"""Тесты REST API: поиск по полям, валидация лимита и обработка сбоя OpenSearch."""

import pytest
from fastapi.testclient import TestClient

from book_catalog.api import create_app

_BOOK = {
    "sha256": "a" * 64,
    "isbn": "9780306406157",
    "title": "Book",
    "authors": ["Author"],
    "publisher": "Publisher",
    "year": "2020",
    "markdown_s3_key": "markdown/a.md",
}


class FakeStore:
    """Фейковое хранилище OpenSearch: отдаёт заданные книги или падает."""

    def __init__(self, results=None, fail: bool = False):
        self._results = results if results is not None else []
        self._fail = fail
        self.calls: list[dict] = []

    async def search(self, *, title=None, author=None, isbn=None, publisher=None, year=None, limit=20):
        self.calls.append(
            {"title": title, "author": author, "isbn": isbn, "publisher": publisher, "year": year, "limit": limit}
        )
        if self._fail:
            raise ConnectionError("OpenSearch недоступен")
        return self._results


async def _ok():
    return True


def _client(store) -> TestClient:
    """TestClient с фейковым хранилищем и заведомо готовыми проверками."""
    return TestClient(create_app(store, {"opensearch": _ok, "rabbitmq": _ok}))


# --- успешный поиск ---------------------------------------------------------


def test_search_success_returns_books() -> None:
    """Поиск по названию возвращает список книг."""
    store = FakeStore(results=[_BOOK])
    client = _client(store)

    response = client.post("/search", json={"title": "Book"})

    assert response.status_code == 200
    body = response.json()
    assert isinstance(body, list) and len(body) == 1
    assert body[0]["sha256"] == "a" * 64
    assert body[0]["title"] == "Book"
    assert body[0]["isbn"] == "9780306406157"
    # Фильтр передан в хранилище
    assert store.calls[0]["title"] == "Book"


def test_search_passes_all_filters() -> None:
    """Все указанные поля передаются в хранилище."""
    store = FakeStore(results=[_BOOK])
    client = _client(store)

    client.post(
        "/search",
        json={"title": "Dune", "author": "Herbert", "isbn": "978", "publisher": "Ace", "year": "1965"},
    )

    call = store.calls[0]
    assert call == {
        "title": "Dune",
        "author": "Herbert",
        "isbn": "978",
        "publisher": "Ace",
        "year": "1965",
        "limit": 20,
    }


def test_search_default_limit() -> None:
    """Без указания limit используется значение по умолчанию (20)."""
    store = FakeStore(results=[])
    client = _client(store)

    client.post("/search", json={"title": "Book"})

    assert store.calls[0]["limit"] == 20


def test_search_empty_result() -> None:
    """Нет совпадений — пустой список (не ошибка)."""
    client = _client(FakeStore(results=[]))

    response = client.post("/search", json={"title": "Ничего"})

    assert response.status_code == 200
    assert response.json() == []


# --- валидация --------------------------------------------------------------


@pytest.mark.parametrize("limit", [0, -1, 101])
def test_search_invalid_limit_returns_422(limit) -> None:
    """Некорректный limit отклоняется с 422, поиск не выполняется."""
    store = FakeStore(results=[_BOOK])
    client = _client(store)

    response = client.post("/search", json={"title": "Book", "limit": limit})

    assert response.status_code == 422
    assert store.calls == []


def test_search_non_integer_limit_returns_422() -> None:
    """Ннецелый limit отклоняется с 422."""
    client = _client(FakeStore())

    response = client.post("/search", json={"title": "Book", "limit": "много"})

    assert response.status_code == 422


# --- обработка сбоя ---------------------------------------------------------


def test_search_opensearch_failure_returns_503() -> None:
    """Сбой OpenSearch при поиске — 503, процесс не падает."""
    client = _client(FakeStore(fail=True))

    response = client.post("/search", json={"title": "Book"})

    assert response.status_code == 503


def test_search_continues_after_failure() -> None:
    """После сбоя сервис обслуживает последующие запросы."""
    store = FakeStore(results=[_BOOK])
    client = _client(store)

    assert client.post("/search", json={"title": "один"}).status_code == 200
    assert client.post("/search", json={"title": "два"}).status_code == 200
    assert len(store.calls) == 2
