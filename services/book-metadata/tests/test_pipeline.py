"""Тесты конвейера: обогащение, карточка без библиографии, дообогащение, пропуски.

Функции БД (``get_by_sha256``/``save_metadata``/``update_metadata``) подменяются;
клиент REST-сервиса метаданных и хранилище — фейковые. Реальный
``isbn.extract_isbn`` работает на текстах с ISBN и без.
"""

from datetime import datetime, timezone

import pytest

from book_metadata import pipeline
from book_metadata.events import ConvertedBookEvent
from book_metadata.models import BookMetadata

pytestmark = pytest.mark.asyncio

SHA = "a" * 64
ISBN = "9780306406157"
MD_WITH_ISBN = "# Книга\n\nISBN: 978-0-306-40615-7\n"
MD_WITHOUT_ISBN = "# Книга\n\nЗдесь нет номера ISBN.\n"


class FakeStorage:
    """Фейковое S3-хранилище: отдаёт заданный Markdown."""

    def __init__(self, markdown: str):
        self._markdown = markdown
        self.downloaded: list[str] = []

    async def download_markdown(self, s3_key, dest):
        self.downloaded.append(s3_key)
        with open(dest, "w", encoding="utf-8") as handle:
            handle.write(self._markdown)
        return self._markdown


class FakeSession:
    """Заглушка сессии: функции БД подменяются в тестах."""


class FakeCardsClient:
    """Заглушка клиента book-cards: отдаёт заданное описание (best-effort)."""

    def __init__(self, description=None):
        self._description = description
        self.calls: list[str] = []

    async def get_description(self, sha256):
        self.calls.append(sha256)
        return self._description


class FakeMetadataClient:
    """Заглушка клиента REST-сервиса метаданных: отдаёт результат или бросает."""

    def __init__(self, result=None, error=None):
        self._result = result
        self._error = error
        self.calls: list[str] = []

    async def fetch_metadata(self, isbn, *, max_attempts=5):
        self.calls.append(isbn)
        if self._error is not None:
            raise self._error
        return self._result


def _event(caption=None, filename=None) -> ConvertedBookEvent:
    return ConvertedBookEvent(
        sha256=SHA, markdown_s3_key="markdown/x.md", caption=caption, filename=filename
    )


def _record(*, isbn, title, source) -> BookMetadata:
    """Существующая запись метаданных (для тестов с existing)."""
    now = datetime.now(timezone.utc)
    return BookMetadata(
        sha256=SHA,
        isbn=isbn,
        markdown_key="markdown/x.md",
        title=title,
        source=source,
        fetched_at=now,
        created_at=now,
    )


def _placeholder() -> BookMetadata:
    """Существующая карточка без библиографии (source=telegram)."""
    return _record(isbn=None, title="Книга без ISBN", source=pipeline.PLACEHOLDER_SOURCE)


def _enriched() -> BookMetadata:
    """Существующая обогащённая запись (source=isbnlib)."""
    return _record(isbn=ISBN, title="Book", source="isbnlib")


def _patch_db(monkeypatch, existing, saved, updated) -> None:
    """Подменяет функции БД: get_by_sha256, save_metadata, update_metadata."""

    async def fake_get(session, sha256):
        return existing

    async def fake_save(session, metadata):
        saved.append(metadata)

    async def fake_update(session, metadata):
        updated.append(metadata)

    monkeypatch.setattr(pipeline.db, "get_by_sha256", fake_get)
    monkeypatch.setattr(pipeline.db, "save_metadata", fake_save)
    monkeypatch.setattr(pipeline.db, "update_metadata", fake_update)


async def test_process_event_enriches_new_book(monkeypatch) -> None:
    """Успех: ISBN извлечён, метаданные найдены — сохранена обогащённая запись."""
    saved, updated = [], []
    _patch_db(monkeypatch, existing=None, saved=saved, updated=updated)
    client = FakeMetadataClient(
        result=({"title": "Book", "authors": ["A"], "publisher": "P", "year": 2020}, "isbnlib")
    )
    storage = FakeStorage(MD_WITH_ISBN)

    metadata = await pipeline.process_event(
        _event(), session=FakeSession(), storage=storage, metadata_client=client
    )

    assert metadata is not None
    assert len(saved) == 1
    assert updated == []
    assert metadata.isbn == ISBN
    assert metadata.title == "Book"
    assert metadata.authors == ["A"]
    assert metadata.publisher == "P"
    assert metadata.year == "2020"
    assert metadata.source == "isbnlib"
    assert client.calls == [ISBN]


async def test_process_event_skips_enriched_book(monkeypatch) -> None:
    """Обогащённая запись уже есть — пропуск без скачивания и сохранения."""
    saved, updated = [], []
    _patch_db(monkeypatch, existing=_enriched(), saved=saved, updated=updated)
    client = FakeMetadataClient(result=({"title": "X"}, "isbnlib"))
    storage = FakeStorage(MD_WITH_ISBN)

    metadata = await pipeline.process_event(
        _event(), session=FakeSession(), storage=storage, metadata_client=client
    )

    assert metadata is None
    assert storage.downloaded == []
    assert saved == []
    assert updated == []
    assert client.calls == []  # клиент не дёргали при пропуске


async def test_process_event_creates_placeholder_without_isbn(monkeypatch) -> None:
    """Нет ISBN в Markdown — карточка без библиографии (isbn=None, title из caption)."""
    saved, updated = [], []
    _patch_db(monkeypatch, existing=None, saved=saved, updated=updated)
    client = FakeMetadataClient(result=({"title": "X"}, "isbnlib"))
    storage = FakeStorage(MD_WITHOUT_ISBN)

    metadata = await pipeline.process_event(
        _event(caption="Название книги", filename="book.pdf"),
        session=FakeSession(),
        storage=storage,
        metadata_client=client,
    )

    assert metadata is not None
    assert len(saved) == 1
    assert updated == []
    assert metadata.isbn is None
    assert metadata.title == "Название книги"
    assert metadata.source == pipeline.PLACEHOLDER_SOURCE
    assert client.calls == []  # без ISBN REST-сервис не запрашивается


async def test_process_event_placeholder_title_from_filename(monkeypatch) -> None:
    """Пустой caption — название берётся из filename."""
    saved, updated = [], []
    _patch_db(monkeypatch, existing=None, saved=saved, updated=updated)
    client = FakeMetadataClient(result=None)  # метаданные не найдены
    storage = FakeStorage(MD_WITH_ISBN)

    metadata = await pipeline.process_event(
        _event(caption=None, filename="book.pdf"),
        session=FakeSession(),
        storage=storage,
        metadata_client=client,
    )

    assert metadata is not None
    assert metadata.title == "book.pdf"
    assert metadata.isbn == ISBN  # ISBN извлечён, но не найден у сервиса
    assert metadata.source == pipeline.PLACEHOLDER_SOURCE


async def test_process_event_creates_placeholder_when_not_found(monkeypatch) -> None:
    """ISBN есть, но сервис ответил «не найдено» — карточка с этим ISBN."""
    saved, updated = [], []
    _patch_db(monkeypatch, existing=None, saved=saved, updated=updated)
    client = FakeMetadataClient(result=None)
    storage = FakeStorage(MD_WITH_ISBN)

    metadata = await pipeline.process_event(
        _event(caption="Название книги"),
        session=FakeSession(),
        storage=storage,
        metadata_client=client,
    )

    assert metadata is not None
    assert len(saved) == 1
    assert metadata.isbn == ISBN
    assert metadata.title == "Название книги"
    assert metadata.source == pipeline.PLACEHOLDER_SOURCE


async def test_process_event_re_enriches_placeholder(monkeypatch) -> None:
    """Placeholder-карточка + метаданные найдены — дообогащение на месте (без дубликата)."""
    saved, updated = [], []
    placeholder = _placeholder()
    _patch_db(monkeypatch, existing=placeholder, saved=saved, updated=updated)
    client = FakeMetadataClient(
        result=({"title": "Book", "authors": ["A"], "year": 2020}, "llm")
    )
    storage = FakeStorage(MD_WITH_ISBN)

    metadata = await pipeline.process_event(
        _event(), session=FakeSession(), storage=storage, metadata_client=client
    )

    assert metadata is placeholder
    assert saved == []  # новая запись не создавалась
    assert len(updated) == 1  # обновлена на месте
    assert placeholder.isbn == ISBN
    assert placeholder.title == "Book"
    assert placeholder.source == "llm"  # source сменился на источник из ответа


async def test_process_event_placeholder_unchanged_when_not_found(monkeypatch) -> None:
    """Placeholder-карточка + метаданные не найдены — запись без изменений."""
    saved, updated = [], []
    placeholder = _placeholder()
    _patch_db(monkeypatch, existing=placeholder, saved=saved, updated=updated)
    client = FakeMetadataClient(result=None)
    storage = FakeStorage(MD_WITH_ISBN)

    metadata = await pipeline.process_event(
        _event(), session=FakeSession(), storage=storage, metadata_client=client
    )

    assert metadata is None
    assert saved == []
    assert updated == []
    assert placeholder.source == pipeline.PLACEHOLDER_SOURCE  # не тронута


async def test_process_event_propagates_fetch_error(monkeypatch) -> None:
    """Сбой получения метаданных — ошибка пробрасывается (для повторов RabbitMQ)."""
    saved, updated = [], []
    _patch_db(monkeypatch, existing=None, saved=saved, updated=updated)
    client = FakeMetadataClient(error=ConnectionError("постоянный сбой"))
    storage = FakeStorage(MD_WITH_ISBN)

    with pytest.raises(ConnectionError):
        await pipeline.process_event(
            _event(),
            session=FakeSession(),
            storage=storage,
            metadata_client=client,
            max_attempts=1,
        )
    assert saved == []
    assert updated == []


async def test_placeholder_title_from_book_cards(monkeypatch) -> None:
    """Нет caption/filename в событии — название берётся из description book-cards."""
    saved, updated = [], []
    _patch_db(monkeypatch, existing=None, saved=saved, updated=updated)
    client = FakeMetadataClient(result=None)  # метаданные не найдены
    storage = FakeStorage(MD_WITH_ISBN)
    cards = FakeCardsClient(description="Название из book-cards")

    metadata = await pipeline.process_event(
        _event(caption=None, filename=None),
        session=FakeSession(),
        storage=storage,
        cards_client=cards,
        metadata_client=client,
    )

    assert metadata is not None
    assert metadata.title == "Название из book-cards"
    assert cards.calls == [SHA]


async def test_placeholder_title_none_when_book_cards_empty(monkeypatch) -> None:
    """Нет caption/filename и в book-cards нет описания — название None, обработка не падает."""
    saved, updated = [], []
    _patch_db(monkeypatch, existing=None, saved=saved, updated=updated)
    client = FakeMetadataClient(result=None)
    storage = FakeStorage(MD_WITH_ISBN)
    cards = FakeCardsClient(description=None)

    metadata = await pipeline.process_event(
        _event(caption=None, filename=None),
        session=FakeSession(),
        storage=storage,
        cards_client=cards,
        metadata_client=client,
    )

    assert metadata is not None
    assert metadata.title is None
    assert metadata.source == pipeline.PLACEHOLDER_SOURCE


async def test_placeholder_prefers_event_caption_over_book_cards(monkeypatch) -> None:
    """Если caption есть в событии — book-cards не запрашивается (без лишнего запроса)."""
    saved, updated = [], []
    _patch_db(monkeypatch, existing=None, saved=saved, updated=updated)
    client = FakeMetadataClient(result=None)
    storage = FakeStorage(MD_WITHOUT_ISBN)
    cards = FakeCardsClient(description="Название из book-cards")

    metadata = await pipeline.process_event(
        _event(caption="Название из события", filename="book.pdf"),
        session=FakeSession(),
        storage=storage,
        cards_client=cards,
        metadata_client=client,
    )

    assert metadata.title == "Название из события"
    assert cards.calls == []  # book-cards не дёргали