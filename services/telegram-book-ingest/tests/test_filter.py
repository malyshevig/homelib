"""Тесты фильтра книжных вложений: книга, несколько книг, мусор, лимит."""

from datetime import datetime, timezone

from telethon import types

from telegram_book_ingest.filter import (
    Attachment,
    BookCandidate,
    MessageLike,
    extract_books,
    is_supported,
)
from telegram_book_ingest.telegram_client import from_telethon_message

DATE = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
MAX_MB = 100


def _message(*attachments: Attachment, caption: str | None = "Название") -> MessageLike:
    """Сообщение с указанными вложениями и caption."""
    return MessageLike(caption=caption, date=DATE, attachments=list(attachments))


def test_supported_book_is_extracted() -> None:
    """Книжное вложение проходит фильтр и несёт метаданные сообщения."""
    message = _message(Attachment("book.epub", 2048, "epub"))

    candidates = extract_books(message, max_size_mb=MAX_MB)

    assert candidates == [
        BookCandidate(
            filename="book.epub",
            caption="Название",
            message_date=DATE,
            size_bytes=2048,
            mime_type="epub",
        )
    ]


def test_multiple_books_in_one_message() -> None:
    """Несколько книжных вложений дают несколько кандидатов."""
    message = _message(
        Attachment("one.epub", 1024, "epub"),
        Attachment("two.pdf", 2048, "pdf"),
    )

    candidates = extract_books(message, max_size_mb=MAX_MB)

    assert [c.filename for c in candidates] == ["one.epub", "two.pdf"]


def test_unsupported_format_is_skipped() -> None:
    """Файл неподдерживаемого формата отбрасывается."""
    message = _message(Attachment("archive.zip", 1024, "zip"))

    assert extract_books(message, max_size_mb=MAX_MB) == []


def test_text_message_has_no_books() -> None:
    """Текстовое сообщение без вложений не даёт кандидатов."""
    assert extract_books(_message(caption="просто текст"), max_size_mb=MAX_MB) == []


def test_oversized_file_is_skipped() -> None:
    """Файл больше MAX_FILE_SIZE_MB отбрасывается до скачивания."""
    message = _message(Attachment("big.epub", (MAX_MB + 1) * 1024 * 1024, "epub"))

    assert extract_books(message, max_size_mb=MAX_MB) == []


def test_is_supported_checks_extension_case_insensitively() -> None:
    """Расширение определяется без учёта регистра."""
    assert is_supported("BOOK.EPUB")
    assert is_supported("book.fb2")
    assert not is_supported("book.txt")
    assert not is_supported("no_extension")


class _FakeFile:
    """Фейк файла сообщения Telethon."""

    def __init__(self, name, size, mime_type=None):
        self.name = name
        self.size = size
        self.mime_type = mime_type


class _FakeMessage:
    """Фейк сообщения Telethon."""

    def __init__(self, message=None, date=None, file=None, media=None):
        self.message = message
        self.date = date
        self.file = file
        self.media = media


def test_from_telethon_message_extracts_document() -> None:
    """Сообщение с документом даёт вложение с именем и размером."""
    document = types.Document(
        id=1,
        access_hash=2,
        file_reference=b"",
        date=DATE,
        mime_type="epub",
        size=2048,
        dc_id=2,
        attributes=[],
    )
    message = _FakeMessage(
        message="Название",
        date=DATE,
        file=_FakeFile("book.epub", 2048, "epub"),
        media=types.MessageMediaDocument(document=document),
    )

    result = from_telethon_message(message)

    assert result.caption == "Название"
    assert result.date == DATE
    assert result.attachments == [Attachment("book.epub", 2048, "epub")]


def test_from_telethon_message_text_has_no_attachments() -> None:
    """Текстовое сообщение Telethon не даёт вложений."""
    message = _FakeMessage(message="текст", date=DATE, file=None)

    assert from_telethon_message(message).attachments == []