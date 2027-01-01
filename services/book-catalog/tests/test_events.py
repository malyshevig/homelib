"""Тесты контракта события book.meta_ready."""

import json

import pytest

from book_catalog.events import MetaReadyEvent

# Корректное событие обогащения (контракт book-metadata)
_EVENT = {
    "event_version": 1,
    "sha256": "a" * 64,
    "isbn": "9780306406157",
    "markdown_s3_key": "markdown/a.md",
    "title": "Book",
    "authors": ["Author"],
    "publisher": "Publisher",
    "year": "2020",
    "source": "openl",
    "enriched_at": "2026-12-27T00:00:00+00:00",
}


def test_from_json_parses_all_fields() -> None:
    """Из события извлекаются все библиографические поля, включая издательство и год."""
    event = MetaReadyEvent.from_json(json.dumps(_EVENT))
    assert event.sha256 == "a" * 64
    assert event.isbn == "9780306406157"
    assert event.title == "Book"
    assert event.authors == ["Author"]
    assert event.publisher == "Publisher"
    assert event.year == "2020"
    assert event.markdown_s3_key == "markdown/a.md"


def test_from_json_parses_filename_and_description() -> None:
    """filename и description (caption) извлекаются из события."""
    event = MetaReadyEvent.from_json(
        json.dumps({**_EVENT, "filename": "book.pdf", "description": "Описание из Telegram"})
    )
    assert event.filename == "book.pdf"
    assert event.description == "Описание из Telegram"


def test_from_json_filename_description_default_none() -> None:
    """При отсутствии filename/description дают None (обратная совместимость)."""
    event = MetaReadyEvent.from_json(json.dumps(_EVENT))
    assert event.filename is None
    assert event.description is None


def test_from_json_accepts_bytes() -> None:
    """Тело сообщения RabbitMQ (bytes) разбирается наравне со строкой."""
    event = MetaReadyEvent.from_json(json.dumps(_EVENT).encode("utf-8"))
    assert event.sha256 == "a" * 64


def test_from_json_optional_fields_default_none() -> None:
    """Необязательные поля при отсутствии дают None."""
    minimal = {"sha256": "b" * 64, "isbn": "9780306406157"}
    event = MetaReadyEvent.from_json(json.dumps(minimal))
    assert event.title is None
    assert event.publisher is None
    assert event.year is None


@pytest.mark.parametrize("missing", ["sha256"])
def test_from_json_requires_fields(missing: str) -> None:
    """Отсутствие обязательного поля (sha256) — ошибка разбора."""
    data = {key: value for key, value in _EVENT.items() if key != missing}
    with pytest.raises(KeyError):
        MetaReadyEvent.from_json(json.dumps(data))


def test_from_json_allows_null_isbn() -> None:
    """Карточка без библиографии: isbn=null разбирается в None (не падает)."""
    data = {**_EVENT, "isbn": None}
    event = MetaReadyEvent.from_json(json.dumps(data))
    assert event.isbn is None
    assert event.sha256 == "a" * 64
    assert event.title == "Book"


def test_from_json_allows_missing_isbn() -> None:
    """Поле isbn отсутствует — разбирается в None (обратная совместимость)."""
    data = {key: value for key, value in _EVENT.items() if key != "isbn"}
    event = MetaReadyEvent.from_json(json.dumps(data))
    assert event.isbn is None
