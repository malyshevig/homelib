"""Тесты извлечения ISBN и получения метаданных (isbnlib.meta подменяется)."""

import pytest

from book_metadata import isbn as isbn_module
from book_metadata.isbn import backoff, extract_isbn, fetch_metadata

# --- backoff ---------------------------------------------------------------


def test_backoff_is_exponential_and_capped() -> None:
    """Задержка растёт экспоненциально и ограничена сверху."""
    assert backoff(1) == 2.0
    assert backoff(2) == 4.0
    assert backoff(10) == 60.0


# --- extract_isbn (задача 2.1) --------------------------------------------


def test_extract_isbn13_with_hyphens() -> None:
    """ISBN-13 с дефисами извлекается и нормализуется."""
    text = "Some book. ISBN: 978-0-306-40615-7 (hardcover)."
    assert extract_isbn(text) == "9780306406157"


def test_extract_isbn13_plain() -> None:
    """ISBN-13 без разделителей извлекается."""
    assert extract_isbn("Code 9780306406157 here") == "9780306406157"


def test_extract_isbn10_with_hyphens() -> None:
    """ISBN-10 с дефисами извлекается и нормализуется."""
    assert extract_isbn("Old book, ISBN 0-306-40615-2") == "0306406152"


def test_extract_isbn10_with_x_check() -> None:
    """ISBN-10 с контрольной X извлекается."""
    assert extract_isbn("Check 080442957X end") == "080442957X"


def test_extract_first_isbn_in_text_order() -> None:
    """При нескольких ISBN берётся первый в порядке появления."""
    text = "First 9780306406157 then 9789027123459"
    assert extract_isbn(text) == "9780306406157"


def test_extract_isbn_absent() -> None:
    """Текст без ISBN — None."""
    assert extract_isbn("Just some text without numbers") is None


def test_extract_isbn_invalid_checksum() -> None:
    """ISBN с некорректной контрольной суммой отбраковывается."""
    assert extract_isbn("ISBN 978-0-306-40615-8 bad") is None


def test_extract_isbn_dirty_text() -> None:
    """Грязный текст без корректного ISBN — None."""
    assert extract_isbn("Price 1234567890123 and 999-abc") is None


def test_extract_isbn_empty_and_none() -> None:
    """Пустая строка и None — None."""
    assert extract_isbn("") is None
    assert extract_isbn(None) is None


# --- fetch_metadata (задача 2.2) ------------------------------------------


def test_fetch_metadata_success(monkeypatch) -> None:
    """Успех: isbnlib.meta возвращает данные, сервис проброшен."""
    calls = []

    def fake_meta(isbn, service="default"):
        calls.append((isbn, service))
        return {"Title": "Book", "Authors": ["Author"]}

    monkeypatch.setattr(isbn_module.isbnlib, "meta", fake_meta)
    meta = fetch_metadata("9780306406157", service="openl")
    assert meta == {"Title": "Book", "Authors": ["Author"]}
    assert calls == [("9780306406157", "openl")]


def test_fetch_metadata_empty_response_no_retry(monkeypatch) -> None:
    """Пустой ответ (ISBN не найден) — None, без повторов."""
    calls = []

    def fake_meta(isbn, service="default"):
        calls.append(1)
        return {}

    monkeypatch.setattr(isbn_module.isbnlib, "meta", fake_meta)
    assert fetch_metadata("9780306406157") is None
    assert len(calls) == 1


def test_fetch_metadata_retries_then_succeeds(monkeypatch) -> None:
    """После сетевых сбоев успех на повторе; паузы только между попытками."""
    calls = []
    sleeps = []

    def fake_meta(isbn, service="default"):
        calls.append(1)
        if len(calls) < 3:
            raise ConnectionError("сетевой сбой")
        return {"Title": "Book"}

    monkeypatch.setattr(isbn_module.isbnlib, "meta", fake_meta)
    meta = fetch_metadata("9780306406157", max_attempts=5, sleep=sleeps.append)
    assert meta == {"Title": "Book"}
    assert len(calls) == 3
    assert len(sleeps) == 2


def test_fetch_metadata_exhausts_and_raises(monkeypatch) -> None:
    """После исчерпания попыток ошибка пробрасывается (для DLQ)."""
    calls = []

    def fake_meta(isbn, service="default"):
        calls.append(1)
        raise ConnectionError("постоянный сбой")

    monkeypatch.setattr(isbn_module.isbnlib, "meta", fake_meta)
    with pytest.raises(ConnectionError):
        fetch_metadata("9780306406157", max_attempts=3, sleep=lambda d: None)
    assert len(calls) == 3
