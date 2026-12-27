"""Модели данных сервиса: диалоги и факты импорта сообщений.

Схема повторяет design.md (решение 3): курсор диалога — timestamp последнего
обработанного сообщения, уникальность сообщения — по тройке
(dialog_id, message_id, book_sha256). Карточки книг вынесены в отдельный
сервис book-cards; связь с ними остаётся только по значению sha256, без FK.
"""

from datetime import datetime

from sqlalchemy import (
    CHAR,
    BigInteger,
    DateTime,
    ForeignKey,
    Integer,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Базовый класс моделей SQLAlchemy."""


class Dialog(Base):
    """Диалог из папки Telegram и курсор последней обработки."""

    __tablename__ = "dialogs"

    # peer id диалога из Telegram, не автоинкремент
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str | None] = mapped_column(Text)
    username: Mapped[str | None] = mapped_column(Text, unique=True)
    cursor_message_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class IngestedMessage(Base):
    """Факт обработки сообщения и статус публикации события."""

    __tablename__ = "ingested_messages"
    __table_args__ = (
        UniqueConstraint(
            "dialog_id", "message_id", "book_sha256", name="uq_ingested_message"
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    dialog_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("dialogs.id"), nullable=False
    )
    message_id: Mapped[int] = mapped_column(Integer, nullable=False)
    # Связь с карточкой книги в сервисе book-cards — по значению sha256, без FK
    book_sha256: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    filename: Mapped[str] = mapped_column(Text, nullable=False)
    caption: Mapped[str | None] = mapped_column(Text)
    message_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    publish_status: Mapped[str] = mapped_column(
        Text, nullable=False, server_default="pending"
    )
    publish_attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    last_error: Mapped[str | None] = mapped_column(Text)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)