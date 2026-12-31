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


# --- fetch_metadata (цепочка сервисов с fallback) ---------------------------


def test_fetch_metadata_success(monkeypatch) -> None:
    """Успех: сервис вернул данные — возвращается пара (метаданные, имя сервиса)."""
    calls = []

    def fake_meta(isbn, service="default"):
        calls.append(service)
        return {"Title": "Book", "Authors": ["Author"]}

    monkeypatch.setattr(isbn_module.isbnlib, "meta", fake_meta)
    result = fetch_metadata("9780306406157", services=("openl",))
    assert result == ({"Title": "Book", "Authors": ["Author"]}, "openl")
    assert calls == ["openl"]


def test_fetch_metadata_falls_back_to_next_service(monkeypatch) -> None:
    """openl вернул пусто — переход к wiki; wiki дал данные."""

    def fake_meta(isbn, service="default"):
        if service == "openl":
            return {}
        if service == "wiki":
            return {"Title": "From wiki"}
        return {}

    monkeypatch.setattr(isbn_module.isbnlib, "meta", fake_meta)
    result = fetch_metadata("9780306406157", services=("openl", "wiki", "goob"))
    assert result == ({"Title": "From wiki"}, "wiki")


def test_fetch_metadata_all_not_found_returns_none(monkeypatch) -> None:
    """Все сервисы ответили «не найдено» — None, без повторов."""
    calls = []

    def fake_meta(isbn, service="default"):
        calls.append(service)
        return {}

    monkeypatch.setattr(isbn_module.isbnlib, "meta", fake_meta)
    assert fetch_metadata("9780306406157", services=("openl", "wiki")) is None
    assert calls == ["openl", "wiki"]


def test_fetch_metadata_retries_then_succeeds(monkeypatch) -> None:
    """Сетевой сбой ретраится внутри сервиса; успех на третьей попытке."""
    calls = []
    sleeps = []

    def fake_meta(isbn, service="default"):
        calls.append(1)
        if len(calls) < 3:
            raise ConnectionError("сетевой сбой")
        return {"Title": "Book"}

    monkeypatch.setattr(isbn_module.isbnlib, "meta", fake_meta)
    result = fetch_metadata(
        "9780306406157", services=("openl",), max_attempts=5, sleep=sleeps.append
    )
    assert result == ({"Title": "Book"}, "openl")
    assert len(calls) == 3
    assert len(sleeps) == 2


def test_fetch_metadata_all_services_error_raises(monkeypatch) -> None:
    """Все сервисы упали сетевыми ошибками — пробрасываем ошибку (для DLQ)."""
    calls = []

    def fake_meta(isbn, service="default"):
        calls.append(service)
        raise ConnectionError("постоянный сбой")

    monkeypatch.setattr(isbn_module.isbnlib, "meta", fake_meta)
    with pytest.raises(ConnectionError):
        fetch_metadata(
            "9780306406157",
            services=("openl", "wiki"),
            max_attempts=2,
            sleep=lambda d: None,
        )
    # 2 сервиса × 2 попытки = 4 вызова
    assert len(calls) == 4


def test_fetch_metadata_not_found_despite_other_errors_returns_none(monkeypatch) -> None:
    """openl ответил «не найдено», wiki/goob упали — None (не топить DLQ из-за 429)."""

    def fake_meta(isbn, service="default"):
        if service == "openl":
            return {}
        raise ConnectionError("сбой сервиса")

    monkeypatch.setattr(isbn_module.isbnlib, "meta", fake_meta)
    assert (
        fetch_metadata(
            "9780306406157",
            services=("openl", "wiki", "goob"),
            max_attempts=1,
            sleep=lambda d: None,
        )
        is None
    )
