"""Юнит-тесты модели карточки книги (без базы данных)."""

from book_cards.models import BookCard


def test_book_card_has_description_column() -> None:
    """Карточка содержит колонку description: текстовую и опциональную."""
    columns = BookCard.__table__.columns
    assert "description" in columns
    description = columns["description"]
    assert description.nullable is True
    # Тип — текстовый (Text), без ограничения длины
    assert description.type.compile(dialect=None) == "TEXT"


def test_book_card_description_defaults_to_none() -> None:
    """Новая карточка без описания создаётся с description=None."""
    card = BookCard(
        sha256="a" * 64,
        s3_key="books/a.epub",
        size_bytes=100,
        mime_type=None,
        created_at=None,
    )
    assert card.description is None
