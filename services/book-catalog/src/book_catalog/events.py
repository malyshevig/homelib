"""Контракт события RabbitMQ ``book.meta_ready`` для сервиса book-catalog.

Входное событие (от book-metadata) содержит библиографические данные книги:
SHA-256, ISBN, ключ Markdown, название, авторов, издательство, год, источник и
время обогащения. Из него сервис формирует документ для индексации в OpenSearch.
Неизвестные поля события игнорируются.
"""

import json
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class MetaReadyEvent:
    """Событие обогащения книги библиографическими данными."""

    sha256: str
    # ISBN может отсутствовать (null) — книги без библиографии (карточки из
    # Telegram) индексируются наравне с остальными
    isbn: str | None
    markdown_s3_key: str | None
    title: str | None
    authors: list | None
    publisher: str | None
    year: str | None
    # Имя исходного файла и описание (caption сообщения Telegram); добавлены
    # для каталожного поиска
    filename: str | None = None
    description: str | None = None

    @classmethod
    def from_json(cls, body: bytes | str) -> "MetaReadyEvent":
        """Разбирает событие из JSON; обязательные поля отсутствуют — ошибка."""
        data: dict[str, Any] = json.loads(body)
        return cls(
            sha256=data["sha256"],
            isbn=data.get("isbn"),
            markdown_s3_key=data.get("markdown_s3_key"),
            title=data.get("title"),
            authors=data.get("authors"),
            publisher=data.get("publisher"),
            year=data.get("year"),
            filename=data.get("filename"),
            description=data.get("description"),
        )
