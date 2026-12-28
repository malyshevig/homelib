"""Смоук-тест: пакет book_search импортируется без ошибок."""

import book_search


def test_package_imports() -> None:
    """Пакет book_search доступен для импорта."""
    assert book_search is not None
