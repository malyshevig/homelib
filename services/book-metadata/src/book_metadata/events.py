"""Контракты событий RabbitMQ сервиса book-metadata.

Входное событие ``book.converted`` (от book-converter) содержит SHA-256 книги
и ключ Markdown-файла; остальные поля игнорируются. Выходное событие
``book.meta_ready`` публикуется после успешного обогащения книги метаданными.
"""

import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any

# Версия контракта событий
EVENT_VERSION = 1


@dataclass(frozen=True)
class ConvertedBookEvent:
    """Событие конвертации книги: данные для извлечения метаданных."""

    sha256: str
    markdown_s3_key: str
    # Проброс из book.ingested через book.converted: название для карточки без
    # библиографии. Опциональны (по умолчанию None) — обратная совместимость.
    caption: str | None = None
    filename: str | None = None

    @classmethod
    def from_json(cls, body: bytes | str) -> "ConvertedBookEvent":
        """Разбирает событие из JSON; обязательные поля отсутствуют — ошибка."""
        data: dict[str, Any] = json.loads(body)
        return cls(
            sha256=data["sha256"],
            markdown_s3_key=data["markdown_s3_key"],
            caption=data.get("caption"),
            filename=data.get("filename"),
        )


@dataclass(frozen=True)
class BookMetaReadyEvent:
    """Событие успешного обогащения книги библиографическими данными."""

    sha256: str
    # ISBN может отсутствовать (null) — для карточки без библиографии
    isbn: str | None
    markdown_s3_key: str | None
    title: str | None
    authors: list | None
    source: str | None
    enriched_at: datetime
    # Издательство и год выпуска; добавлены для каталожного поиска (book-catalog)
    publisher: str | None = None
    year: str | None = None
    # Имя исходного файла и описание (caption сообщения Telegram); добавлены
    # для каталожного поиска (book-catalog)
    filename: str | None = None
    description: str | None = None

    def to_json(self) -> str:
        """Сериализует событие в JSON с ISO-датой и версией контракта."""
        return json.dumps(
            {
                "event_version": EVENT_VERSION,
                "sha256": self.sha256,
                "isbn": self.isbn,
                "markdown_s3_key": self.markdown_s3_key,
                "title": self.title,
                "authors": self.authors,
                "publisher": self.publisher,
                "year": self.year,
                "filename": self.filename,
                "description": self.description,
                "source": self.source,
                "enriched_at": self.enriched_at.isoformat(),
            },
            ensure_ascii=False,
        )
