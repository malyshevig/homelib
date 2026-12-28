"""Конвертеры книг в Markdown.

Единый протокол ``MarkdownConverter`` позволяет конвейеру работать с разными
движками конвертации и тестировать конвейер без реальных моделей и бинарников:
PDF конвертирует marker (лениая загрузка тяжёлых моделей), EPUB — pandoc.
Импорт marker/pypandoc выполняется внутри методов, чтобы модуль оставался
импортируемым без установленных конвертеров.
"""

from pathlib import Path
from typing import Protocol

# Форматы, которые сервис конвертирует
PDF = "pdf"
EPUB = "epub"
SUPPORTED_FORMATS = (PDF, EPUB)

# Маркеры формата в MIME-типах и расширениях файлов
_PDF_MIME = "application/pdf"
_EPUB_MIME = "application/epub+zip"


class UnsupportedFormatError(Exception):
    """Формат книги не поддерживается для конвертации."""


class MarkdownConverter(Protocol):
    """Протокол конвертера: файл книги → текст Markdown."""

    def convert(self, path: str | Path) -> str: ...


class MarkerPdfConverter:
    """Конвертация PDF в Markdown через marker.

    Модели marker тяжёлые, поэтому конвертер создаётся лениво и кэшируется
    между вызовами. Импорт marker выполняется при первом создании.
    """

    def __init__(self) -> None:
        self._converter = None

    def _ensure_converter(self):
        """Создаёт конвертер marker с моделями при первом использовании."""
        if self._converter is None:
            from marker.converters.pdf import PdfConverter
            from marker.models import create_model_dict

            self._converter = PdfConverter(artifact_dict=create_model_dict())
        return self._converter

    def convert(self, path: str | Path) -> str:
        from marker.output import text_from_rendered

        rendered = self._ensure_converter()(str(path))
        text, _, _ = text_from_rendered(rendered)
        return text


class PandocEpubConverter:
    """Конвертация EPUB в Markdown через pandoc (pypandoc)."""

    def convert(self, path: str | Path) -> str:
        import pypandoc

        return pypandoc.convert_file(str(path), "gfm")


def detect_format(mime_type: str | None, filename: str | None) -> str | None:
    """Определяет конвертируемый формат книги по MIME-типу или расширению.

    Возвращает ``pdf``/``epub`` либо ``None``, если формат не поддерживается.
    """
    if mime_type:
        lowered = mime_type.lower()
        if lowered == _PDF_MIME:
            return PDF
        if lowered == _EPUB_MIME:
            return EPUB
    if filename:
        suffix = Path(filename).suffix.lower().lstrip(".")
        if suffix == PDF:
            return PDF
        if suffix == EPUB:
            return EPUB
    return None


# Кэш конвертеров по формату: модели marker создаются один раз
_converters: dict[str, MarkdownConverter] = {}


def get_converter(fmt: str) -> MarkdownConverter:
    """Возвращает конвертер для формата, кэшируя экземпляры между вызовами."""
    fmt = fmt.lower()
    if fmt not in SUPPORTED_FORMATS:
        raise UnsupportedFormatError(f"Неподдерживаемый формат конвертации: {fmt}")
    if fmt not in _converters:
        _converters[fmt] = (
            MarkerPdfConverter() if fmt == PDF else PandocEpubConverter()
        )
    return _converters[fmt]