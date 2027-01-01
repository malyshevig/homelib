"""Тесты конвейера: успех, пропуски и сбой конвертации."""

import pytest

from book_converter.events import BookIngestedEvent
from book_converter.pipeline import convert_event

pytestmark = pytest.mark.asyncio

SHA = "a" * 64


class FakeStorage:
    def __init__(self, markdown_exists=False, book_content=b"content"):
        self._markdown_exists = markdown_exists
        self.book_content = book_content
        self.uploaded: dict = {}
        self.downloaded: list = []

    async def markdown_exists(self, sha256):
        return self._markdown_exists

    async def download_book(self, s3_key, dest):
        self.downloaded.append(s3_key)
        with open(dest, "wb") as handle:
            handle.write(self.book_content)

    async def upload_markdown(self, sha256, markdown_text):
        self.uploaded[sha256] = markdown_text
        return f"markdown/{sha256}.md"


class FakePublisher:
    def __init__(self):
        self.published: list = []

    async def publish_converted(self, event):
        self.published.append(event)


class FakeConverter:
    def __init__(self, result="# markdown", error=None):
        self.result = result
        self.error = error

    def convert(self, path):
        if self.error:
            raise self.error
        return self.result


def _event(mime="application/epub+zip", filename="book.epub"):
    return BookIngestedEvent(
        sha256=SHA, s3_key="books/x.epub", mime_type=mime, filename=filename
    )


async def test_convert_event_success() -> None:
    """Успешная конвертация: Markdown загружен, событие опубликовано."""
    storage, publisher = FakeStorage(), FakePublisher()
    captured: list = []

    def converter_for(fmt):
        captured.append(fmt)
        return FakeConverter(result="# Название")

    status = await convert_event(_event(), storage, publisher, converter_for=converter_for)

    assert status == "converted"
    assert captured == ["epub"]
    assert storage.downloaded == ["books/x.epub"]
    assert storage.uploaded[SHA] == "# Название"
    assert len(publisher.published) == 1
    assert publisher.published[0].format == "epub"
    assert publisher.published[0].markdown_s3_key == f"markdown/{SHA}.md"


async def test_convert_event_skips_when_already_converted() -> None:
    """Уже сконвертированная книга пропускается без загрузки и публикации."""
    storage, publisher = FakeStorage(markdown_exists=True), FakePublisher()

    status = await convert_event(
        _event(), storage, publisher, converter_for=lambda fmt: FakeConverter()
    )

    assert status == "skipped"
    assert storage.downloaded == []
    assert storage.uploaded == {}
    assert publisher.published == []


async def test_convert_event_skips_unsupported_format() -> None:
    """Неподдерживаемый формат пропускается штатно."""
    storage, publisher = FakeStorage(), FakePublisher()
    event = _event(mime="text/plain", filename="book.txt")

    status = await convert_event(
        event, storage, publisher, converter_for=lambda fmt: FakeConverter()
    )

    assert status == "skipped"
    assert storage.downloaded == []
    assert publisher.published == []


async def test_convert_event_raises_on_conversion_error() -> None:
    """Сбой конвертации пробрасывается наверх (для повторов на уровне RabbitMQ)."""
    storage, publisher = FakeStorage(), FakePublisher()
    converter = FakeConverter(error=ValueError("сбой конвертации"))

    with pytest.raises(ValueError):
        await convert_event(
            _event(), storage, publisher, converter_for=lambda fmt: converter
        )

    assert publisher.published == []


async def test_convert_event_passes_caption_and_filename() -> None:
    """caption/filename входного book.ingested пробрасываются в book.converted."""
    storage, publisher = FakeStorage(), FakePublisher()
    event = BookIngestedEvent(
        sha256=SHA,
        s3_key="books/x.epub",
        mime_type="application/epub+zip",
        filename="book.epub",
        caption="Название книги",
    )

    status = await convert_event(
        event, storage, publisher, converter_for=lambda fmt: FakeConverter()
    )

    assert status == "converted"
    published = publisher.published[0]
    assert published.caption == "Название книги"
    assert published.filename == "book.epub"