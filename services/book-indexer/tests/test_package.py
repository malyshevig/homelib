"""Смоук-тест: пакет book_indexer импортируется без ошибок."""

import book_indexer


def test_package_imports() -> None:
    """Пакет book_indexer доступен для импорта."""
    assert book_indexer is not None
