"""Модель данных сервиса: карточка книги.

Карточка дедуплицируется по SHA-256 содержимого (первичный ключ). Поля
``sha256``, ``s3_key`` и ``size_bytes`` производны от содержимого файла и
неизменяемы; обновлению подлежит только ``mime_type``. ``description`` —
описание книги (например, текст сообщения Telegram), задаётся при создании.
"""

from datetime import datetime

from sqlalchemy import CHAR, BigInteger, DateTime, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Базовый класс моделей SQLAlchemy."""


class BookCard(Base):
    """Карточка книги: метаданные файла и ссылка на объект в хранилище."""

    __tablename__ = "book_cards"

    # SHA-256 содержимого — первичный ключ и ключ дедупликации
    sha256: Mapped[str] = mapped_column(CHAR(64), primary_key=True)
    s3_key: Mapped[str] = mapped_column(Text, nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    mime_type: Mapped[str | None] = mapped_column(Text)
    # Описание книги (текст сообщения Telegram); задаётся при создании
    description: Mapped[str | None] = mapped_column(Text)
    # Имя исходного файла книги; задаётся при создании, обновляется при backfill
    filename: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)