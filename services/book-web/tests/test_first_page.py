"""Тесты рендера первой страницы: PDF → PNG, не-PDF → None.

PDF для теста генерируется самим PyMuPDF (без внешних файлов).
"""

import pytest
import pymupdf as fitz  # PyMuPDF

from book_web.first_page import FirstPageRenderer, is_pdf


def _make_pdf() -> bytes:
    """Генерирует минимальный PDF с одной страницей."""
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Тестовая страница")
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


class _FakeBody:
    def __init__(self, data: bytes):
        self._data = data

    def read(self) -> bytes:
        return self._data


class FakeS3:
    """Фейковый S3: get_object отдаёт заданное тело, записывает вызовы."""

    def __init__(self, body: bytes):
        self._body = body
        self.calls: list[dict] = []

    def get_object(self, Bucket, Key):
        self.calls.append({"Bucket": Bucket, "Key": Key})
        return {"Body": _FakeBody(self._body)}


# --- is_pdf (чистая функция) ------------------------------------------------


def test_is_pdf_by_mime() -> None:
    assert is_pdf("books/x.epub", "application/pdf") is True


def test_is_pdf_by_extension() -> None:
    assert is_pdf("books/x.PDF", None) is True


def test_is_pdf_false_for_other_formats() -> None:
    assert is_pdf("books/x.epub", "application/epub+zip") is False
    assert is_pdf("books/x.fb2", None) is False


# --- FirstPageRenderer ------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.asyncio
async def test_get_first_page_pdf_returns_png() -> None:
    """Для PDF возвращается PNG первой страницы."""
    s3 = FakeS3(_make_pdf())
    renderer = FirstPageRenderer(s3, "homelib")

    png = await renderer.get_first_page("books/x.pdf", "application/pdf")

    assert png is not None
    assert png.startswith(b"\x89PNG")  # сигнатура PNG
    assert s3.calls == [{"Bucket": "homelib", "Key": "books/x.pdf"}]


@pytest.mark.asyncio
@pytest.mark.asyncio
async def test_get_first_page_non_pdf_returns_none() -> None:
    """Для не-PDF форматов — None (заглушка/обложка на уровне API), S3 не дёргается."""
    s3 = FakeS3(b"not a pdf")
    renderer = FirstPageRenderer(s3, "homelib")

    result = await renderer.get_first_page("books/x.epub", "application/epub+zip")

    assert result is None
    assert s3.calls == []
