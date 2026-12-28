"""Тесты конвейера: успех, пропуски, сбой и идемпотентность.

Функции БД (``exists_by_sha256``/``save_metadata``) и ``isbn.fetch_metadata``
подменяются; хранилище — фейковое. Реальный ``isbn.extract_isbn`` работает на
текстах с ISBN и без.
"""

import pytest

from book_metadata import pipeline
from book_metadata.events import ConvertedBookEvent

pytestmark = pytest.mark.asyncio

SHA = "a" * 64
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


def _event() -> ConvertedBookEvent:
    return ConvertedBookEvent(sha256=SHA, markdown_s3_key="markdown/x.md")


def _patch_db(monkeypatch, exists: bool, saved: list) -> None:
    """Подменяет функции БД: проверка наличия и сохранение."""

    async def fake_exists(session, sha256):
        return exists

    async def fake_save(session, metadata):
        saved.append(metadata)

    monkeypatch.setattr(pipeline.db, "exists_by_sha256", fake_exists)
    monkeypatch.setattr(pipeline.db, "save_metadata", fake_save)


async def test_process_event_success(monkeypatch) -> None:
    """Успех: ISBN извлечён, метаданные получены, запись сохранена."""
    saved: list = []
    _patch_db(monkeypatch, exists=False, saved=saved)
    monkeypatch.setattr(
        pipeline.isbn,
        "fetch_metadata",
        lambda *a, **k: {
            "Title": "Book",
            "Authors": ["A"],
            "Publisher": "P",
            "Year": 2020,
        },
    )
    storage = FakeStorage(MD_WITH_ISBN)

    metadata = await pipeline.process_event(
        _event(),
        session=FakeSession(),
        storage=storage,
        metadata_service="openl",
        sleep=lambda d: None,
    )

    assert metadata is not None
    assert storage.downloaded == ["markdown/x.md"]
    assert len(saved) == 1
    assert metadata.sha256 == SHA
    assert metadata.isbn == "9780306406157"
    assert metadata.title == "Book"
    assert metadata.authors == ["A"]
    assert metadata.year == "2020"
    assert metadata.source == "openl"


async def test_process_event_skips_when_already_exists(monkeypatch) -> None:
    """Повтор события: запись уже есть — пропуск без скачивания и сохранения."""
    saved: list = []
    _patch_db(monkeypatch, exists=True, saved=saved)
    storage = FakeStorage(MD_WITH_ISBN)

    metadata = await pipeline.process_event(
        _event(), session=FakeSession(), storage=storage, sleep=lambda d: None
    )

    assert metadata is None
    assert storage.downloaded == []
    assert saved == []


async def test_process_event_skips_without_isbn(monkeypatch) -> None:
    """Нет ISBN в Markdown — пропуск, метаданные не запрашиваются."""
    saved: list = []
    _patch_db(monkeypatch, exists=False, saved=saved)

    def fail_fetch(*a, **k):
        raise AssertionError("fetch_metadata не должен вызываться")

    monkeypatch.setattr(pipeline.isbn, "fetch_metadata", fail_fetch)
    storage = FakeStorage(MD_WITHOUT_ISBN)

    metadata = await pipeline.process_event(
        _event(), session=FakeSession(), storage=storage, sleep=lambda d: None
    )

    assert metadata is None
    assert saved == []


async def test_process_event_skips_when_metadata_not_found(monkeypatch) -> None:
    """ISBN не найден в сервисе (пустой ответ) — пропуск без сохранения."""
    saved: list = []
    _patch_db(monkeypatch, exists=False, saved=saved)
    monkeypatch.setattr(pipeline.isbn, "fetch_metadata", lambda *a, **k: {})
    storage = FakeStorage(MD_WITH_ISBN)

    metadata = await pipeline.process_event(
        _event(), session=FakeSession(), storage=storage, sleep=lambda d: None
    )

    assert metadata is None
    assert saved == []


async def test_process_event_propagates_fetch_error(monkeypatch) -> None:
    """Сбой получения метаданных — ошибка пробрасывается (для повторов)."""
    saved: list = []
    _patch_db(monkeypatch, exists=False, saved=saved)

    def fail_fetch(*a, **k):
        raise ConnectionError("постоянный сбой")

    monkeypatch.setattr(pipeline.isbn, "fetch_metadata", fail_fetch)
    storage = FakeStorage(MD_WITH_ISBN)

    with pytest.raises(ConnectionError):
        await pipeline.process_event(
            _event(),
            session=FakeSession(),
            storage=storage,
            max_attempts=1,
            sleep=lambda d: None,
        )
    assert saved == []
