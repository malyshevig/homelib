"""Тесты REST API book-web с фейковыми источниками данных."""

import pytest
from fastapi.testclient import TestClient

from book_web.api import create_app


class FakeSearch:
    def __init__(self, books=None, fail=False):
        self._books = books or []
        self._fail = fail
        self.calls = []

    async def search(self, query=None, *, fields=None, limit=20, offset=0):
        self.calls.append({"query": query, "fields": fields, "limit": limit, "offset": offset})
        if self._fail:
            raise ConnectionError("opensearch down")
        return self._books


class FakeMetadataDB:
    def __init__(self, authors=None, publishers=None, card=None, sha256s=None, fail=False):
        self._authors = authors or []
        self._publishers = publishers or []
        self._card = card
        self._sha256s = sha256s or set()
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

    async def list_sha256s(self):
        if self._fail:
            raise ConnectionError("db down")
        return self._sha256s


class FakeCardsClient:
    def __init__(self, card=None, books=None, fail=False):
        self._card = card
        self._books = books or []
        self._fail = fail

    async def get_card(self, sha256):
        if self._fail:
            raise ConnectionError("book-cards down")
        return self._card

    async def list_books(self):
        if self._fail:
            raise ConnectionError("book-cards down")
        return self._books


class FakeFirstPage:
    def __init__(self, png=b"\x89PNGfake", fail=False):
        self._png = png
        self._fail = fail

    async def get_first_page(self, s3_key, mime_type):
        if self._fail:
            raise ConnectionError("render down")
        return self._png


class FakeS3Body:
    """Заглушка S3 StreamingBody: чтение контента частями."""

    def __init__(self, content: bytes):
        self._content = content
        self._pos = 0

    def read(self, amt: int = -1) -> bytes:
        if self._pos >= len(self._content):
            return b""
        if amt is None or amt < 0:
            chunk = self._content[self._pos:]
        else:
            chunk = self._content[self._pos:self._pos + amt]
        self._pos += len(chunk)
        return chunk


class FakeMarkdownStorage:
    def __init__(self, exists=False, content=b"original-bytes"):
        self._exists = exists
        self._content = content
        self.calls = []

    async def markdown_exists(self, sha256):
        self.calls.append(sha256)
        return self._exists

    def get_object_body(self, s3_key):
        return FakeS3Body(self._content)


class FakePublisher:
    def __init__(self, fail=False):
        self._fail = fail
        self.converted = []
        self.ingested = []

    async def publish_converted(self, **kwargs):
        if self._fail:
            raise ConnectionError("rabbit down")
        self.converted.append(kwargs)

    async def publish_ingested(self, **kwargs):
        if self._fail:
            raise ConnectionError("rabbit down")
        self.ingested.append(kwargs)


async def _ok():
    return True


def _client(
    search=None,
    metadata_db=None,
    cards_client=None,
    first_page=None,
    markdown_storage=None,
    publisher=None,
) -> TestClient:
    return TestClient(
        create_app(
            search or FakeSearch(),
            metadata_db or FakeMetadataDB(),
            cards_client or FakeCardsClient(),
            first_page or FakeFirstPage(),
            markdown_storage or FakeMarkdownStorage(),
            publisher or FakePublisher(),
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
    assert search.calls[0] == {"query": "dune", "fields": {}, "limit": 5, "offset": 0}


def test_books_enriched_with_created_at() -> None:
    """Дата получения подтягивается из book-cards по sha256."""
    sha = "a" * 64
    search = FakeSearch(books=[{"sha256": sha, "title": "Dune"}])
    cards = FakeCardsClient(
        books=[{"sha256": sha, "created_at": "2027-01-01T10:00:00Z", "filename": "dune.pdf"}]
    )
    client = _client(search=search, cards_client=cards)

    response = client.get("/api/books")

    assert response.status_code == 200
    assert response.json()[0]["created_at"] == "2027-01-01T10:00:00Z"


def test_books_created_at_null_when_card_missing() -> None:
    """Книги нет в book-cards — дата получения null (список не падает)."""
    search = FakeSearch(books=[{"sha256": "a" * 64, "title": "Dune"}])
    client = _client(search=search, cards_client=FakeCardsClient(books=[]))

    response = client.get("/api/books")

    assert response.status_code == 200
    assert response.json()[0]["created_at"] is None


def test_books_without_created_at_when_cards_unavailable() -> None:
    """book-cards недоступен — список отдаётся без даты получения (не 5xx)."""
    search = FakeSearch(books=[{"sha256": "a" * 64, "title": "Dune"}])
    client = _client(search=search, cards_client=FakeCardsClient(fail=True))

    response = client.get("/api/books")

    assert response.status_code == 200
    assert "created_at" not in response.json()[0]


def test_books_field_search_passes_fields() -> None:
    """Параметры полей передаются в поиск как {поле индекса: значение} (логическое И)."""
    search = FakeSearch(books=[])
    client = _client(search=search)

    response = client.get(
        "/api/books", params={"title": "Python", "author": "Лутц", "filename": "book.pdf"}
    )

    assert response.status_code == 200
    assert search.calls[0]["fields"] == {
        "title": "Python",
        "authors": "Лутц",  # автор в индексе — authors
        "filename": "book.pdf",
    }


def test_books_empty_fields_when_no_params() -> None:
    """Без параметров полей fields пуст (match_all / старый q)."""
    search = FakeSearch(books=[])
    client = _client(search=search)

    response = client.get("/api/books")

    assert response.status_code == 200
    assert search.calls[0]["fields"] == {}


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


def test_book_card_includes_file_data_from_cards() -> None:
    """Карточка дополняется данными файла из book-cards (имя, размер, MIME)."""
    sha = "a" * 64
    card = {"sha256": sha, "title": "Dune", "authors": ["Frank Herbert"]}
    cards = FakeCardsClient(
        card={"sha256": sha, "filename": "Dune.pdf", "size_bytes": 123, "mime_type": "application/pdf"}
    )
    client = _client(metadata_db=FakeMetadataDB(card=card), cards_client=cards)

    response = client.get(f"/api/books/{sha}")

    assert response.status_code == 200
    body = response.json()
    assert body["title"] == "Dune"
    assert body["filename"] == "Dune.pdf"
    assert body["size_bytes"] == 123
    assert body["mime_type"] == "application/pdf"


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


# --- /api/books/without-metadata --------------------------------------------


def test_without_metadata_returns_books_missing_from_meta() -> None:
    """Возвращает книги из book-cards, отсутствующие в book_metadata, с has_markdown, filename и description."""
    sha_a, sha_b = "a" * 64, "b" * 64
    cards = FakeCardsClient(
        books=[
            {"sha256": sha_a, "s3_key": f"books/{sha_a}.pdf", "mime_type": "application/pdf", "size_bytes": 100, "filename": "Книга А.pdf", "description": "Описание А", "created_at": "2026-01-01"},
            {"sha256": sha_b, "s3_key": f"books/{sha_b}.pdf", "mime_type": "application/pdf", "size_bytes": 200, "created_at": "2026-01-02"},
        ]
    )
    client = _client(
        cards_client=cards,
        metadata_db=FakeMetadataDB(sha256s={sha_b}),
        markdown_storage=FakeMarkdownStorage(exists=True),
    )

    response = client.get("/api/books/without-metadata")

    assert response.status_code == 200
    data = response.json()
    assert len(data) == 1
    assert data[0]["sha256"] == sha_a
    assert data[0]["has_markdown"] is True
    assert data[0]["filename"] == "Книга А.pdf"
    assert data[0]["description"] == "Описание А"


def test_without_metadata_empty_when_all_enriched() -> None:
    """Все книги имеют метаданные — пустой список."""
    sha_a = "a" * 64
    cards = FakeCardsClient(books=[{"sha256": sha_a, "s3_key": f"books/{sha_a}.pdf"}])
    client = _client(cards_client=cards, metadata_db=FakeMetadataDB(sha256s={sha_a}))
    assert client.get("/api/books/without-metadata").json() == []


def test_without_metadata_cards_unavailable_returns_502() -> None:
    """Недоступность book-cards — 502, процесс не падает."""
    client = _client(cards_client=FakeCardsClient(fail=True))
    assert client.get("/api/books/without-metadata").status_code == 502


# --- /api/books/{sha256}/reprocess ------------------------------------------


def test_reprocess_publishes_converted_when_markdown_exists() -> None:
    """Markdown есть — публикуется book.converted (повтор обогащения) с caption и filename."""
    sha = "a" * 64
    cards = FakeCardsClient(
        card={
            "sha256": sha,
            "s3_key": f"books/{sha}.pdf",
            "mime_type": "application/pdf",
            "description": "Название книги",
            "filename": "Kniga_2024.pdf",
        }
    )
    publisher = FakePublisher()
    client = _client(
        cards_client=cards,
        markdown_storage=FakeMarkdownStorage(exists=True),
        publisher=publisher,
    )

    response = client.post(f"/api/books/{sha}/reprocess")

    assert response.status_code == 200
    assert response.json()["has_markdown"] is True
    assert len(publisher.converted) == 1
    assert publisher.converted[0]["sha256"] == sha
    assert publisher.converted[0]["markdown_s3_key"] == f"markdown/{sha}.md"
    assert publisher.converted[0]["caption"] == "Название книги"
    # filename из карточки — для каталожного поиска (иначе индекс потеряет имя)
    assert publisher.converted[0]["filename"] == "Kniga_2024.pdf"
    assert publisher.ingested == []


def test_reprocess_publishes_ingested_when_no_markdown() -> None:
    """Markdown нет — публикуется book.ingested (повторная конвертация) с caption и filename."""
    sha = "a" * 64
    cards = FakeCardsClient(
        card={
            "sha256": sha,
            "s3_key": f"books/{sha}.pdf",
            "mime_type": "application/pdf",
            "description": "Название книги",
            "filename": "Kniga_2024.pdf",
        }
    )
    publisher = FakePublisher()
    client = _client(
        cards_client=cards,
        markdown_storage=FakeMarkdownStorage(exists=False),
        publisher=publisher,
    )

    response = client.post(f"/api/books/{sha}/reprocess")

    assert response.status_code == 200
    assert response.json()["has_markdown"] is False
    assert len(publisher.ingested) == 1
    assert publisher.ingested[0]["sha256"] == sha
    assert publisher.ingested[0]["caption"] == "Название книги"
    # filename из карточки, а не имя из s3_key
    assert publisher.ingested[0]["filename"] == "Kniga_2024.pdf"
    assert publisher.converted == []


def test_reprocess_ingested_falls_back_to_key_filename() -> None:
    """В карточке нет filename — book.ingested получает имя файла из s3_key."""
    sha = "a" * 64
    cards = FakeCardsClient(
        card={
            "sha256": sha,
            "s3_key": f"books/{sha}.pdf",
            "mime_type": "application/pdf",
        }
    )
    publisher = FakePublisher()
    client = _client(
        cards_client=cards,
        markdown_storage=FakeMarkdownStorage(exists=False),
        publisher=publisher,
    )

    response = client.post(f"/api/books/{sha}/reprocess")

    assert response.status_code == 200
    assert publisher.ingested[0]["filename"] == f"{sha}.pdf"


def test_reprocess_book_not_found_returns_404() -> None:
    """Книги нет в book-cards — 404."""
    client = _client(cards_client=FakeCardsClient(card=None))
    assert client.post(f"/api/books/{'b' * 64}/reprocess").status_code == 404


def test_reprocess_rabbit_unavailable_returns_503() -> None:
    """Недоступность RabbitMQ при публикации — 503, процесс не падает."""
    sha = "a" * 64
    cards = FakeCardsClient(
        card={"sha256": sha, "s3_key": f"books/{sha}.pdf", "mime_type": "application/pdf"}
    )
    client = _client(
        cards_client=cards,
        markdown_storage=FakeMarkdownStorage(exists=True),
        publisher=FakePublisher(fail=True),
    )
    assert client.post(f"/api/books/{sha}/reprocess").status_code == 503


# --- /api/books/{sha256}/download -------------------------------------------


def test_download_returns_file_with_filename() -> None:
    """Скачивание отдаёт оригинал из S3 с Content-Disposition (имя файла)."""
    sha = "a" * 64
    cards = FakeCardsClient(
        card={
            "sha256": sha,
            "s3_key": f"books/{sha}.pdf",
            "mime_type": "application/pdf",
            "filename": "Изучаем Python.pdf",
        }
    )
    client = _client(
        cards_client=cards, markdown_storage=FakeMarkdownStorage(content=b"%PDF-14 fake")
    )

    response = client.get(f"/api/books/{sha}/download")

    assert response.status_code == 200
    assert response.content == b"%PDF-14 fake"
    assert response.headers["content-type"] == "application/pdf"
    cd = response.headers["content-disposition"]
    assert cd.startswith("attachment")
    assert "filename*=UTF-8''" in cd  # UTF-8 имя (RFC 5987)


def test_download_falls_back_to_s3_key_filename() -> None:
    """Без filename в карточке имя берётся из ключа S3."""
    sha = "a" * 64
    cards = FakeCardsClient(
        card={"sha256": sha, "s3_key": f"books/{sha}.epub", "mime_type": "application/epub+zip"}
    )
    client = _client(cards_client=cards, markdown_storage=FakeMarkdownStorage(content=b"x"))

    response = client.get(f"/api/books/{sha}/download")

    assert response.status_code == 200
    assert f"books/{sha}.epub".rsplit("/", 1)[-1] in response.headers["content-disposition"]


def test_download_book_not_found_returns_404() -> None:
    """Скачивание неизвестной книги — 404."""
    client = _client(cards_client=FakeCardsClient(card=None))
    assert client.get(f"/api/books/{'b' * 64}/download").status_code == 404
