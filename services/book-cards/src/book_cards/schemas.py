"""Pydantic-схемы карточки книги для REST API.

``sha256`` проходит строгую валидацию: строка ровно из 64 шестнадцатеричных
символов. Поля ``s3_key`` и ``size_bytes`` обязательны при создании;
обновлению подлежит только ``mime_type``.
"""

import re
from datetime import datetime

from pydantic import BaseModel, ConfigDict, field_validator

# SHA-256 в шестнадцатеричном representation — ровно 64 символа [0-9a-f]
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class BookCardCreate(BaseModel):
    """Данные новой карточки книги при создании."""

    sha256: str
    s3_key: str
    size_bytes: int
    mime_type: str | None = None
    # Описание книги (например, текст сообщения Telegram); опционально
    description: str | None = None
    # Имя исходного файла книги; опционально
    filename: str | None = None

    @field_validator("sha256")
    @classmethod
    def _sha256_format(cls, value: str) -> str:
        """SHA-256 должен быть строкой из 64 шестнадцатеричных символов."""
        if not _SHA256_RE.match(value):
            raise ValueError("sha256 должен быть строкой из 64 шестнадцатеричных символов")
        return value

    @field_validator("size_bytes")
    @classmethod
    def _size_non_negative(cls, value: int) -> int:
        """Размер файла не может быть отрицательным."""
        if value < 0:
            raise ValueError("size_bytes должен быть неотрицательным")
        return value


class BookCardRead(BaseModel):
    """Карточка книги в ответе API."""

    model_config = ConfigDict(from_attributes=True)

    sha256: str
    s3_key: str
    size_bytes: int
    mime_type: str | None
    description: str | None
    filename: str | None
    created_at: datetime


class BookCardUpdate(BaseModel):
    """Изменяемые поля карточки: MIME-тип и имя файла (для backfill)."""

    mime_type: str | None = None
    filename: str | None = None