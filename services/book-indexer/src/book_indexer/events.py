"""Контракты событий RabbitMQ сервиса book-indexer.

Входное событие ``book.converted`` (от book-converter) содержит SHA-256 книги
и ключ Markdown-файла в S3; остальные поля события игнорируются. Сервис
событий не публикует — результат индексации хранится только в Qdrant.
"""

import json
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ConvertedBookEvent:
    """Событие конвертации книги: данные для индексации Markdown."""

    sha256: str
    markdown_s3_key: str

    @classmethod
    def from_json(cls, body: bytes | str) -> "ConvertedBookEvent":
        """Разбирает событие из JSON; обязательные поля отсутствуют — ошибка."""
        data: dict[str, Any] = json.loads(body)
        return cls(
            sha256=data["sha256"],
            markdown_s3_key=data["markdown_s3_key"],
        )
