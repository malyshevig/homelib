"""Тесты извлечения ISBN из Markdown (isbnlib)."""

from book_metadata.isbn import backoff, extract_isbn

# --- backoff ---------------------------------------------------------------


def test_backoff_is_exponential_and_capped() -> None:
    """Задержка растёт экспоненциально и ограничена сверху."""
    assert backoff(1) == 2.0
    assert backoff(2) == 4.0
    assert backoff(10) == 60.0


# --- extract_isbn ----------------------------------------------------------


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