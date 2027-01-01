"""Контракты событий RabbitMQ сервиса book-converter.

Входное событие ``book.ingested`` (от telegram-book-ingest) содержит ключ
исходной книги в S3, её SHA-256, MIME-тип и имя файла. Выходное событие
``book.converted`` публикуется после успешной конвертации и содержит ключ
сохранённого Markdown. Неизвестные поля входного события игнорируются.
"""

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

# Версия контракта событий
EVENT_VERSION = 1


@dataclass(frozen=True)
class BookIngestedEvent:
    """Событие импорта книги: данные, необходимые для конвертации."""

    sha256: str
    s3_key: str
    mime_type: str | None
    filename: str | None
    # Текст сообщения Telegram; пробрасывается в book.converted для карточки
    # без библиографии (название книги). Опционален (по умолчанию None) —
    # обратная совместимость с прямыми конструкторами.
    caption: str | None = None

    @classmethod
    def from_json(cls, body: bytes | str) -> "BookIngestedEvent":
        """Разбирает событие из JSON; обязательные поля отсутствуют — ошибка."""
        data: dict[str, Any] = json.loads(body)
        return cls(
            sha256=data["sha256"],
            s3_key=data["s3_key"],
            mime_type=data.get("mime_type"),
            filename=data.get("filename"),
            caption=data.get("caption"),
        )


@dataclass(frozen=True)
class BookConvertedEvent:
    """Событие успешной конвертации книги в Markdown."""

    sha256: str
    s3_key: str
    markdown_s3_key: str
    format: str
    converted_at: datetime
    # Проброс из входного book.ingested: название книги для карточки без
    # библиографии. Опциональны (по умолчанию None) — обратная совместимость.
    caption: str | None = None
    filename: str | None = None

    @classmethod
    def now(
        cls,
        *,
        sha256: str,
        s3_key: str,
        markdown_s3_key: str,
        format: str,
        caption: str | None = None,
        filename: str | None = None,
    ):
        """Создаёт событие с текущим временем конвертации (UTC)."""
        return cls(
            sha256=sha256,
            s3_key=s3_key,
            markdown_s3_key=markdown_s3_key,
            format=format,
            converted_at=datetime.now(timezone.utc),
            caption=caption,
            filename=filename,
        )

    def to_json(self) -> str:
        """Сериализует событие в JSON с ISO-датой и версией контракта."""
        return json.dumps(
            {
                "event_version": EVENT_VERSION,
                "sha256": self.sha256,
                "s3_key": self.s3_key,
                "markdown_s3_key": self.markdown_s3_key,
                "format": self.format,
                "converted_at": self.converted_at.isoformat(),
                "caption": self.caption,
                "filename": self.filename,
            },
            ensure_ascii=False,
        )