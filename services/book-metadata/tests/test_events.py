"""Тесты контрактов событий: разбор ``book.converted`` и сборка ``book.meta_ready``."""

import json
from datetime import datetime, timezone

import pytest

from book_metadata.events import BookMetaReadyEvent, ConvertedBookEvent


def test_from_json_extracts_required_fields() -> None:
    """sha256 и markdown_s3_key извлекаются, остальные поля игнорируются."""
    body = json.dumps(
        {
            "event_version": 1,
            "sha256": "a" * 64,
            "s3_key": "books/x.epub",
            "markdown_s3_key": "markdown/x.md",
            "format": "epub",
            "converted_at": "2026-12-27T00:00:00+00:00",
        }
    )
    event = ConvertedBookEvent.from_json(body)
    assert event.sha256 == "a" * 64
    assert event.markdown_s3_key == "markdown/x.md"


def test_from_json_missing_field_raises() -> None:
    """Отсутствие обязательного поля — ошибка."""
    with pytest.raises(KeyError):
        ConvertedBookEvent.from_json(json.dumps({"sha256": "a" * 64}))


def test_meta_ready_event_to_json() -> None:
    """book.meta_ready сериализуется со всеми полями контракта и ISO-датой."""
    event = BookMetaReadyEvent(
        sha256="a" * 64,
        isbn="9780306406157",
        markdown_s3_key="markdown/x.md",
        title="Book",
        authors=["Author"],
        source="openl",
        enriched_at=datetime(2026, 12, 27, 12, 0, 0, tzinfo=timezone.utc),
        publisher="Publisher",
        year="2020",
    )
    payload = json.loads(event.to_json())
    assert payload["event_version"] == 1
    assert payload["sha256"] == "a" * 64
    assert payload["isbn"] == "9780306406157"
    assert payload["markdown_s3_key"] == "markdown/x.md"
    assert payload["title"] == "Book"
    assert payload["authors"] == ["Author"]
    assert payload["publisher"] == "Publisher"
    assert payload["year"] == "2020"
    assert payload["source"] == "openl"
    assert payload["enriched_at"] == "2026-12-27T12:00:00+00:00"


def test_meta_ready_event_publisher_year_optional() -> None:
    """Издательство и год необязательны; по умолчанию пустые."""
    event = BookMetaReadyEvent(
        sha256="a" * 64,
        isbn="9780306406157",
        markdown_s3_key=None,
        title=None,
        authors=None,
        source=None,
        enriched_at=datetime(2026, 12, 27, 12, 0, 0, tzinfo=timezone.utc),
    )
    assert event.publisher is None
    assert event.year is None
    payload = json.loads(event.to_json())
    assert payload["publisher"] is None
    assert payload["year"] is None


def test_from_json_parses_caption_and_filename() -> None:
    """caption/filename извлекаются из book.converted; при отсутствии — None."""
    body = json.dumps(
        {
            "sha256": "a" * 64,
            "markdown_s3_key": "markdown/x.md",
            "caption": "Название",
            "filename": "book.pdf",
        }
    )
    event = ConvertedBookEvent.from_json(body)
    assert event.caption == "Название"
    assert event.filename == "book.pdf"

    minimal = json.dumps({"sha256": "a" * 64, "markdown_s3_key": "markdown/x.md"})
    parsed = ConvertedBookEvent.from_json(minimal)
    assert parsed.caption is None
    assert parsed.filename is None


def test_meta_ready_event_allows_null_isbn() -> None:
    """Карточка без библиографии: book.meta_ready с isbn=null сериализуется."""
    event = BookMetaReadyEvent(
        sha256="a" * 64,
        isbn=None,
        markdown_s3_key="markdown/x.md",
        title="Книга без ISBN",
        authors=None,
        source="telegram",
        enriched_at=datetime(2026, 12, 31, 12, 0, 0, tzinfo=timezone.utc),
    )
    payload = json.loads(event.to_json())
    assert payload["isbn"] is None
    assert payload["source"] == "telegram"
