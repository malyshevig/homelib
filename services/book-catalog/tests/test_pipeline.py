"""Тесты конвейера: индексация документа и идемпотентность."""

import pytest

from book_catalog.events import MetaReadyEvent
from book_catalog.pipeline import process_event

_EVENT = MetaReadyEvent(
    sha256="a" * 64,
    isbn="9780306406157",
    markdown_s3_key="markdown/a.md",
    title="Book",
    authors=["Author"],
    publisher="Publisher",
    year="2020",
)


class FakeStore:
    """Фейковое хранилище OpenSearch: записывает проиндексированные документы."""

    def __init__(self, fail: bool = False):
        self._fail = fail
        self.indexed: list[dict] = []

    async def index_book(self, document: dict) -> None:
        if self._fail:
            raise ConnectionError("OpenSearch недоступен")
        self.indexed.append(document)


@pytest.mark.asyncio
async def test_process_event_indexes_document() -> None:
    """Событие превращается в документ со всеми библиографическими полями."""
    store = FakeStore()

    await process_event(_EVENT, store=store)

    assert len(store.indexed) == 1
    doc = store.indexed[0]
    assert doc["sha256"] == "a" * 64
    assert doc["isbn"] == "9780306406157"
    assert doc["title"] == "Book"
    assert doc["authors"] == ["Author"]
    assert doc["publisher"] == "Publisher"
    assert doc["year"] == "2020"
    assert doc["markdown_s3_key"] == "markdown/a.md"


@pytest.mark.asyncio
async def test_process_event_indexes_filename_and_description() -> None:
    """Документ содержит filename и description (поля поиска)."""
    store = FakeStore()
    event = MetaReadyEvent(
        sha256="a" * 64,
        isbn=None,
        markdown_s3_key="markdown/a.md",
        title="Book",
        authors=None,
        publisher=None,
        year=None,
        filename="book.pdf",
        description="Описание из Telegram",
    )

    await process_event(event, store=store)

    doc = store.indexed[0]
    assert doc["filename"] == "book.pdf"
    assert doc["description"] == "Описание из Telegram"


@pytest.mark.asyncio
async def test_process_event_propagates_failure() -> None:
    """Сбой OpenSearch пробрасывается — слой RabbitMQ повторит обработку."""
    store = FakeStore(fail=True)
    with pytest.raises(ConnectionError):
        await process_event(_EVENT, store=store)


@pytest.mark.asyncio
async def test_process_event_repeat_is_idempotent() -> None:
    """Повторная обработка той же книги индексируется тем же документом (_id=sha256)."""
    store = FakeStore()

    await process_event(_EVENT, store=store)
    await process_event(_EVENT, store=store)

    # Оба вызова записали один и тот же документ; дедупликация — по sha256 (_id)
    assert store.indexed[0] == store.indexed[1]
    assert store.indexed[0]["sha256"] == "a" * 64
