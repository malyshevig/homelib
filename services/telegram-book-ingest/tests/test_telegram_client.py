"""Тесты адаптера Telethon: сессия и преобразование сообщений."""

from datetime import datetime, timezone

import pytest
from telethon import types

from telegram_book_ingest.config import Settings
from telegram_book_ingest.telegram_client import create_client, from_telethon_message


def _settings(session: str) -> Settings:
    """Минимальный валидный конфиг с заданной строкой сессии."""
    return Settings(
        telegram_api_id=1,
        telegram_api_hash="hash",
        telegram_session=session,
        telegram_folder="books",
        database_url="postgresql+asyncpg://db:5432/homelib",
        s3_endpoint_url="http://minio:9000",
        s3_bucket="books",
        s3_access_key="key",
        s3_secret_key="secret",
        rabbitmq_url="amqp://rabbit:5672/",
        max_file_size_mb=100,
    )


def test_create_client_rejects_invalid_session() -> None:
    """Невалидная строка сессии пробрасывает ValueError, а не падает тихо."""
    with pytest.raises(ValueError):
        create_client(_settings("not-a-valid-session"))


class _FakeFile:
    """Минимальная замена telethon.tl.custom.File с именем, размером и MIME."""

    def __init__(self, name, size, mime_type=None):
        self.name = name
        self.size = size
        self.mime_type = mime_type


class _FakeMessage:
    """Минимальная замена telethon.tl.custom.Message для фильтра."""

    def __init__(self, media, file=None, text=None, date=None):
        self.media = media
        self.file = file
        self.message = text
        self.date = date or datetime(2026, 1, 1, tzinfo=timezone.utc)


def _document_media() -> types.MessageMediaDocument:
    """Настоящий MessageMediaDocument с минимальным Document."""
    document = types.Document(
        id=1,
        access_hash=2,
        file_reference=b"",
        date=datetime(2026, 1, 1, tzinfo=timezone.utc),
        mime_type="application/epub+zip",
        size=100,
        dc_id=2,
        attributes=[],
    )
    return types.MessageMediaDocument(document=document)


def test_from_telethon_message_extracts_document() -> None:
    """Сообщение с документом даёт вложение с именем, размером и MIME."""
    message = _FakeMessage(
        media=_document_media(),
        file=_FakeFile("book.epub", 100, "application/epub+zip"),
        text="Название книги",
    )
    result = from_telethon_message(message)
    assert len(result.attachments) == 1
    assert result.attachments[0].filename == "book.epub"
    assert result.attachments[0].size_bytes == 100
    assert result.attachments[0].mime_type == "application/epub+zip"
    assert result.caption == "Название книги"


def test_from_telethon_message_ignores_webpage_preview() -> None:
    """Превью веб-страницы не даёт вложений, даже если file имеет имя и размер.

    Регрессия: у MessageMediaWebPage Telethon может вернуть документ превью
    через message.file, а iter_download(message) на таком сообщении падает
    с TypeError — сервис не должен принимать превью за вложение.
    """
    webpage = types.WebPage(
        id=1, url="https://example.com", display_url="example.com", hash=123
    )
    message = _FakeMessage(
        media=types.MessageMediaWebPage(webpage=webpage),
        file=_FakeFile("book.pdf", 200, "application/pdf"),
    )
    result = from_telethon_message(message)
    assert result.attachments == []


def test_from_telethon_message_text_only() -> None:
    """Текстовое сообщение без медиа даёт пустой список вложений."""
    message = _FakeMessage(media=None, file=None, text="Привет")
    result = from_telethon_message(message)
    assert result.attachments == []
    assert result.caption == "Привет"