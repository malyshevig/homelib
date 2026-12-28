"""Смоук-тест: пакет book_metadata импортируется без ошибок."""

import book_metadata


def test_package_imports() -> None:
    """Пакет book_metadata доступен для импорта."""
    assert book_metadata is not None
