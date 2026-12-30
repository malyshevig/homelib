"""Смоук-тест: пакет book_rag импортируется без ошибок."""

import book_rag


def test_package_imports() -> None:
    """Пакет book_rag доступен для импорта."""
    assert book_rag is not None
