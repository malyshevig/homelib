"""Юнит-тесты событий: разбор book.ingested и сериализация book.converted."""

import json
from datetime import datetime, timezone

import pytest

from book_converter.events import EVENT_VERSION, BookConvertedEvent, BookIngestedEvent

SHA = "a" * 64

# Полное входное событие с лишними полями (они должны игнорироваться)
INGESTED_JSON = json.dumps(
    {
        "event_version": 1,
        "dialog_id": 1,
        "sha256": SHA,
        "s3_key": "books/x.epub",
        "mime_type": "application/epub+zip",
        "filename": "x.epub",
        "size_bytes": 100,
        "caption": "название",
    }
)


def test_parse_ingested_event_extracts_needed_fields() -> None:
    """Из входного события извлекаются поля, нужные для конвертации."""
    event = BookIngestedEvent.from_json(INGESTED_JSON)

    assert event.sha256 == SHA
    assert event.s3_key == "books/x.epub"
    assert event.mime_type == "application/epub+zip"
    assert event.filename == "x.epub"


def test_parse_ingested_event_missing_required_field() -> None:
    """Отсутствие обязательного поля приводит к ошибке разбора."""
    with pytest.raises(KeyError):
        BookIngestedEvent.from_json(json.dumps({"sha256": SHA}))


def test_converted_event_to_json_contract() -> None:
    """Выходное событие сериализуется по контракту book.converted."""
    event = BookConvertedEvent(
        sha256=SHA,
        s3_key="books/x.epub",
        markdown_s3_key=f"markdown/{SHA}.md",
        format="epub",
        converted_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )

    data = json.loads(event.to_json())

    assert data["event_version"] == EVENT_VERSION
    assert data["sha256"] == SHA
    assert data["s3_key"] == "books/x.epub"
    assert data["markdown_s3_key"] == f"markdown/{SHA}.md"
    assert data["format"] == "epub"
    assert data["converted_at"] == "2026-01-01T00:00:00+00:00"


def test_converted_event_now_sets_utc_time() -> None:
    """BookConvertedEvent.now проставляет текущее время в UTC."""
    event = BookConvertedEvent.now(
        sha256=SHA, s3_key="k", markdown_s3_key="m", format="pdf"
    )

    assert event.converted_at.tzinfo is not None
    assert event.format == "pdf"


def test_parse_ingested_event_caption() -> None:
    """caption из входного события извлекается; при отсутствии поля — None."""
    assert BookIngestedEvent.from_json(INGESTED_JSON).caption == "название"

    no_caption = json.dumps({"sha256": SHA, "s3_key": "books/x.pdf"})
    assert BookIngestedEvent.from_json(no_caption).caption is None


def test_converted_event_serializes_caption_and_filename() -> None:
    """Выходное событие содержит caption/filename; по умолчанию оба — None."""
    event = BookConvertedEvent.now(
        sha256=SHA,
        s3_key="books/x.pdf",
        markdown_s3_key=f"markdown/{SHA}.md",
        format="pdf",
        caption="Название книги",
        filename="book.pdf",
    )
    data = json.loads(event.to_json())
    assert data["caption"] == "Название книги"
    assert data["filename"] == "book.pdf"

    # Обратная совместимость: без явной передачи caption/filename — None
    default_data = json.loads(
        BookConvertedEvent.now(
            sha256=SHA, s3_key="k", markdown_s3_key="m", format="pdf"
        ).to_json()
    )
    assert default_data["caption"] is None
    assert default_data["filename"] is None