"""Тесты схем карточки книги: валидация SHA-256 и обязательных полей."""

import pytest
from pydantic import ValidationError

from book_cards.schemas import BookCardCreate

VALID_SHA = "a" * 64


def test_valid_create_card() -> None:
    """Валидная карточка создаётся и сохраняет поля."""
    card = BookCardCreate(
        sha256=VALID_SHA, s3_key="books/x.epub", size_bytes=100, mime_type="epub"
    )

    assert card.sha256 == VALID_SHA
    assert card.mime_type == "epub"


def test_invalid_sha256_rejected() -> None:
    """SHA-256 не из 64 hex-символов отклоняется."""
    with pytest.raises(ValidationError, match="sha256"):
        BookCardCreate(sha256="not-a-hash", s3_key="books/x.epub", size_bytes=100)


def test_short_sha256_rejected() -> None:
    """Слишком короткий SHA-256 отклоняется."""
    with pytest.raises(ValidationError):
        BookCardCreate(sha256="a" * 63, s3_key="books/x.epub", size_bytes=100)


def test_negative_size_rejected() -> None:
    """Отрицательный размер отклоняется."""
    with pytest.raises(ValidationError):
        BookCardCreate(sha256=VALID_SHA, s3_key="books/x.epub", size_bytes=-1)


def test_mime_type_optional() -> None:
    """MIME-тип необязателен при создании."""
    card = BookCardCreate(sha256=VALID_SHA, s3_key="books/x.epub", size_bytes=100)

    assert card.mime_type is None


def test_description_optional() -> None:
    """Описание необязательно при создании; по умолчанию пусто."""
    card = BookCardCreate(sha256=VALID_SHA, s3_key="books/x.epub", size_bytes=100)

    assert card.description is None


def test_description_accepted() -> None:
    """Переданное описание сохраняется в схеме."""
    card = BookCardCreate(
        sha256=VALID_SHA,
        s3_key="books/x.epub",
        size_bytes=100,
        description="Текст сообщения Telegram",
    )

    assert card.description == "Текст сообщения Telegram"