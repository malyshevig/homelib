"""Смоук-тест: пакет book_catalog импортируется без ошибок."""

import book_catalog


def test_package_imports() -> None:
    """Пакет book_catalog доступен для импорта."""
    assert book_catalog is not None
