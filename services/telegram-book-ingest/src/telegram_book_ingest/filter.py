"""Отбор книжных вложений из сообщений Telegram.

Фильтр работает с минимальным представлением сообщения (:class:`MessageLike`),
поэтому не зависит от Telethon и тестируется на фейках. Размер вложения берётся
из метаданных Telegram до скачивания и сравнивается с ``MAX_FILE_SIZE_MB``.
"""

from dataclasses import dataclass, field
from datetime import datetime

# Поддерживаемые книжные форматы (spec.md, «Отбор книжных вложений»)
ALLOWED_EXTENSIONS = frozenset({"fb2", "epub", "pdf", "djvu", "mobi", "azw3"})
_BYTES_PER_MB = 1024 * 1024


@dataclass(frozen=True)
class Attachment:
    """Вложение сообщения: имя файла, размер в байтах и MIME-тип."""

    filename: str
    size_bytes: int
    mime_type: str | None = None


@dataclass(frozen=True)
class MessageLike:
    """Минимальное представление сообщения для фильтра."""

    caption: str | None
    date: datetime
    attachments: list[Attachment] = field(default_factory=list)


@dataclass(frozen=True)
class BookCandidate:
    """Книжное вложение, прошедшее фильтр, с метаданными сообщения."""

    filename: str
    caption: str | None
    message_date: datetime
    size_bytes: int
    mime_type: str | None


def is_supported(filename: str) -> bool:
    """Проверяет, относится ли файл к поддерживаемым книжным форматам."""
    extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    return extension in ALLOWED_EXTENSIONS


def extract_books(message: MessageLike, *, max_size_mb: int) -> list[BookCandidate]:
    """Возвращает книжные вложения в пределах лимита размера.

    Неподдерживаемые форматы и файлы больше ``max_size_mb`` отбрасываются;
    текстовое сообщение без вложений даёт пустой список.
    """
    limit_bytes = max_size_mb * _BYTES_PER_MB
    candidates: list[BookCandidate] = []
    for attachment in message.attachments:
        if not is_supported(attachment.filename):
            continue
        if attachment.size_bytes > limit_bytes:
            continue
        candidates.append(
            BookCandidate(
                filename=attachment.filename,
                caption=message.caption,
                message_date=message.date,
                size_bytes=attachment.size_bytes,
                mime_type=attachment.mime_type,
            )
        )
    return candidates