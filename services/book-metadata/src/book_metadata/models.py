"""Модель данных сервиса: библиографические метаданные книг.

Схема повторяет design.md (решение 3): таблица ``book_metadata`` связывает
SHA-256 книги с ISBN и метаданными из открытых веб-сервисов. ``UNIQUE(sha256)``
обеспечивает идемпотентность: повторная обработка той же книги не создаёт
дубликат. ISBN не уникален — разные файлы одной книги дают разные SHA-256.
"""

from datetime import datetime

from sqlalchemy import JSON, BigInteger, DateTime, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Базовый класс моделей SQLAlchemy."""


class BookMetadata(Base):
    """Библиографические метаданные книги, обогащённые по ISBN."""

    __tablename__ = "book_metadata"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    # Идентификатор книги и ключ идемпотентности
    sha256: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    # Нормализованный ISBN-13; NULL — для карточки без библиографии, если ISBN
    # не удалось извлечь из Markdown (см. изменение book-metadata-fallback-card)
    isbn: Mapped[str | None] = mapped_column(Text)
    # Исходный Markdown-файл книги в S3
    markdown_key: Mapped[str | None] = mapped_column(Text)
    # Метаданные из веб-сервисов (Google Books / Open Library)
    title: Mapped[str | None] = mapped_column(Text)
    authors: Mapped[list | None] = mapped_column(JSON)
    publisher: Mapped[str | None] = mapped_column(Text)
    year: Mapped[str | None] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    cover_url: Mapped[str | None] = mapped_column(Text)
    subjects: Mapped[list | None] = mapped_column(JSON)
    # Сервис-источник метаданных
    source: Mapped[str | None] = mapped_column(Text)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
