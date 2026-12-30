"""Смоук-тест: пакет book_web импортируется без ошибок."""

import book_web


def test_package_imports() -> None:
    """Пакет book_web доступен для импорта."""
    assert book_web is not None
