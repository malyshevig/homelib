"""Тесты REST API book-web с фейковыми источниками данных."""

import pytest
from fastapi.testclient import TestClient

from book_web.api import create_app


class FakeSearch:
    def __init__(self, books=None, fail=False):
        self._books = books or []
        self._fail = fail
        self.calls = []

    async def search(self, query=None, *, limit=20, offset=0):
        self.calls.append({"query": query, "limit": limit, "offset": offset})
        if self._fail:
            raise ConnectionError("opensearch down")
        return self._books


class FakeMetadataDB:
    def __init__(self, authors=None, publishers=None, card=None, fail=False):
        self._authors = authors or []
        self._publishers = publishers or []
        self._card = card
        self._fail = fail
        self.author_calls = []
        self.publisher_calls = []

    async def list_authors(self, prefix=None):
        self.author_calls.append(prefix)
        if self._fail:
            raise ConnectionError("db down")
        return self._authors

    async def list_publishers(self, prefix=None):
        self.publisher_calls.append(prefix)
        if self._fail:
            raise ConnectionError("db down")
        return self._publishers

    async def get_card(self, sha256):
        if self._fail:
            raise ConnectionError("db down")
        return self._card


class FakeCardsClient:
    def __init__(self, card=None, fail=False):
        self._card = card
        self._fail = fail

    async def get_card(self, sha256):
        if self._fail:
            raise ConnectionError("book-cards down")
        return self._card


class FakeFirstPage:
    def __init__(self, png=b"\x89PNGfake", fail=False):
        self._png = png
        self._fail = fail

    async def get_first_page(self, s3_key, mime_type):
        if self._fail:
            raise ConnectionError("render down")
        return self._png


async def _ok():
    return True


def _client(search=None, metadata_db=None, cards_client=None, first_page=None) -> TestClient:
    return TestClient(
        create_app(
            search or FakeSearch(),
            metadata_db or FakeMetadataDB(),
            cards_client or FakeCardsClient(),
            first_page or FakeFirstPage(),
            {"opensearch": _ok, "s3": _ok},
        )
    )


# --- /api/books -------------------------------------------------------------


def test_books_returns_list() -> None:
    search = FakeSearch(books=[{"sha256": "a" * 64, "title": "Dune"}])
    client = _client(search=search)

    response = client.get("/api/books", params={"q": "dune", "limit": 5})

    assert response.status_code == 200
    assert response.json()[0]["title"] == "Dune"
    assert search.calls[0] == {"query": "dune", "limit": 5, "offset": 0}


def test_books_failure_returns_503() -> None:
    client = _client(search=FakeSearch(fail=True))
    assert client.get("/api/books").status_code == 503


def test_books_invalid_limit_returns_422() -> None:
    client = _client()
    assert client.get("/api/books", params={"limit": 0}).status_code == 422
    assert client.get("/api/books", params={"limit": 101}).status_code == 422


# --- /api/authors и /api/publishers ----------------------------------------


def test_authors_returns_list_with_prefix() -> None:
    db = FakeMetadataDB(authors=["Frank Herbert"])
    client = _client(metadata_db=db)

    response = client.get("/api/authors", params={"q": "Frank"})

    assert response.status_code == 200
    assert response.json() == ["Frank Herbert"]
    assert db.author_calls == ["Frank"]


def test_publishers_returns_list() -> None:
    db = FakeMetadataDB(publishers=["Ace Books"])
    client = _client(metadata_db=db)

    response = client.get("/api/publishers", params={"q": "Ace"})

    assert response.status_code == 200
    assert response.json() == ["Ace Books"]
    assert db.publisher_calls == ["Ace"]


def test_authors_failure_returns_503() -> None:
    client = _client(metadata_db=FakeMetadataDB(fail=True))
    assert client.get("/api/authors").status_code == 503


# --- /api/books/{sha256} ----------------------------------------------------


def test_book_card_found() -> None:
    card = {"sha256": "a" * 64, "title": "Dune", "authors": ["Frank Herbert"]}
    client = _client(metadata_db=FakeMetadataDB(card=card))

    response = client.get(f"/api/books/{'a' * 64}")

    assert response.status_code == 200
    assert response.json()["title"] == "Dune"


def test_book_card_not_found_returns_404() -> None:
    client = _client(metadata_db=FakeMetadataDB(card=None))
    assert client.get(f"/api/books/{'b' * 64}").status_code == 404


# --- /api/books/{sha256}/first-page ----------------------------------------


def test_first_page_pdf_returns_png() -> None:
    cards = FakeCardsClient(card={"s3_key": "books/a.pdf", "mime_type": "application/pdf"})
    client = _client(cards_client=cards, first_page=FakeFirstPage(png=b"\x89PNGreal"))

    response = client.get(f"/api/books/{'a' * 64}/first-page")

    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.content == b"\x89PNGreal"


def test_first_page_non_pdf_returns_placeholder() -> None:
    """Для не-PDF (first_page вернул None) — заглушка, а не ошибка."""
    cards = FakeCardsClient(card={"s3_key": "books/a.epub", "mime_type": "application/epub+zip"})
    client = _client(cards_client=cards, first_page=FakeFirstPage(png=None))

    response = client.get(f"/api/books/{'a' * 64}/first-page")

    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.content.startswith(b"\x89PNG")  # заглушка


def test_first_page_book_not_found_returns_404() -> None:
    client = _client(cards_client=FakeCardsClient(card=None))
    assert client.get(f"/api/books/{'b' * 64}/first-page").status_code == 404


def test_first_page_render_failure_returns_502() -> None:
    cards = FakeCardsClient(card={"s3_key": "books/a.pdf", "mime_type": "application/pdf"})
    client = _client(cards_client=cards, first_page=FakeFirstPage(fail=True))
    assert client.get(f"/api/books/{'a' * 64}/first-page").status_code == 502
