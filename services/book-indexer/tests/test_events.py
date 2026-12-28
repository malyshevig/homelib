"""Тесты контракта события book.converted."""

import json

import pytest

from book_indexer.events import ConvertedBookEvent

# Корректное событие конвертации (контракт book-converter)
_EVENT = {
    "event_version": 1,
    "sha256": "a" * 64,
    "s3_key": "books/abc.epub",
    "markdown_s3_key": "markdown/abc.md",
    "format": "epub",
    "converted_at": "2026-12-27T00:00:00+00:00",
}


def test_from_json_parses_required_fields() -> None:
    """Из события извлекаются sha256 и ключ Markdown; лишние поля игнорируются."""
    event = ConvertedBookEvent.from_json(json.dumps(_EVENT))
    assert event.sha256 == "a" * 64
    assert event.markdown_s3_key == "markdown/abc.md"


def test_from_json_accepts_bytes() -> None:
    """Тело сообщения RabbitMQ (bytes) разбирается наравне со строкой."""
    event = ConvertedBookEvent.from_json(json.dumps(_EVENT).encode("utf-8"))
    assert event.sha256 == "a" * 64


@pytest.mark.parametrize("missing", ["sha256", "markdown_s3_key"])
def test_from_json_requires_fields(missing: str) -> None:
    """Отсутствие обязательного поля — ошибка разбора."""
    data = {key: value for key, value in _EVENT.items() if key != missing}
    with pytest.raises(KeyError):
        ConvertedBookEvent.from_json(json.dumps(data))
