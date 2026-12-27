"""Смоук-тест каркаса: пакет устанавливается и импортируется."""

import telegram_book_ingest


def test_package_importable() -> None:
    """Пакет доступен для импорта и объявляет версию."""
    assert telegram_book_ingest.__version__