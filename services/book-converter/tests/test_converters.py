"""Юнит-тесты конвертеров: определение формата, выбор и адаптеры с подменой."""

import sys
import types

import pytest

from book_converter.converters import (
    EPUB,
    PDF,
    MarkerPdfConverter,
    PandocEpubConverter,
    UnsupportedFormatError,
    detect_format,
    get_converter,
)


# --- detect_format ---------------------------------------------------------


def test_detect_format_by_mime() -> None:
    """Формат определяется по MIME-типу."""
    assert detect_format("application/pdf", None) == PDF
    assert detect_format("application/epub+zip", None) == EPUB


def test_detect_format_by_filename() -> None:
    """Формат определяется по расширению файла (регистронезависимо)."""
    assert detect_format(None, "book.epub") == EPUB
    assert detect_format(None, "BOOK.PDF") == PDF


def test_detect_format_unsupported_returns_none() -> None:
    """Неподдерживаемый формат и пустой вход дают None."""
    assert detect_format("text/plain", "x.txt") is None
    assert detect_format(None, None) is None


# --- get_converter ---------------------------------------------------------


def test_get_converter_returns_pdf_converter() -> None:
    """Для PDF возвращается MarkerPdfConverter."""
    assert isinstance(get_converter(PDF), MarkerPdfConverter)


def test_get_converter_returns_epub_converter() -> None:
    """Для EPUB возвращается PandocEpubConverter."""
    assert isinstance(get_converter(EPUB), PandocEpubConverter)


def test_get_converter_raises_for_unsupported() -> None:
    """Неподдерживаемый формат приводит к UnsupportedFormatError."""
    with pytest.raises(UnsupportedFormatError):
        get_converter("fb2")


# --- адаптеры с подменой библиотек -----------------------------------------


def _install_fake_pandoc(monkeypatch) -> None:
    """Подменяет pypandoc фиктивным модулем."""
    fake = types.ModuleType("pypandoc")
    fake.convert_file = lambda path, fmt: f"# {path}:{fmt}"
    monkeypatch.setitem(sys.modules, "pypandoc", fake)


def _install_fake_marker(monkeypatch) -> None:
    """Подменяет marker фиктивными модулями (PdfConverter, модели, output)."""
    marker = types.ModuleType("marker")
    converters = types.ModuleType("marker.converters")
    pdf_mod = types.ModuleType("marker.converters.pdf")
    models = types.ModuleType("marker.models")
    output = types.ModuleType("marker.output")

    class FakePdfConverter:
        def __init__(self, artifact_dict=None):
            self.artifact_dict = artifact_dict

        def __call__(self, path):
            return f"rendered<{path}>"

    pdf_mod.PdfConverter = FakePdfConverter
    models.create_model_dict = lambda: {"fake": True}
    output.text_from_rendered = lambda rendered: (rendered.upper(), {}, {})

    marker.converters = converters
    converters.pdf = pdf_mod
    monkeypatch.setitem(sys.modules, "marker", marker)
    monkeypatch.setitem(sys.modules, "marker.converters", converters)
    monkeypatch.setitem(sys.modules, "marker.converters.pdf", pdf_mod)
    monkeypatch.setitem(sys.modules, "marker.models", models)
    monkeypatch.setitem(sys.modules, "marker.output", output)


def test_pandoc_converter_calls_pypandoc(monkeypatch) -> None:
    """PandocEpubConverter вызывает pypandoc.convert_file с форматом gfm."""
    _install_fake_pandoc(monkeypatch)

    result = PandocEpubConverter().convert("book.epub")

    assert result == "# book.epub:gfm"


def test_marker_converter_converts_and_caches(monkeypatch) -> None:
    """MarkerPdfConverter конвертирует через marker и кэширует конвертер."""
    _install_fake_marker(monkeypatch)
    converter = MarkerPdfConverter()

    first = converter.convert("book.pdf")
    cached = converter._converter
    second = converter.convert("book.pdf")

    assert first == "RENDERED<BOOK.PDF>"
    assert second == first
    assert converter._converter is cached  # конвертер создан один раз