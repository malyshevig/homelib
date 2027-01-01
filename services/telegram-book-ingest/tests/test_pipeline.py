"""Интеграционный тест конвейера: полный цикл с фейками Telegram/S3/брокера."""

import os
from datetime import datetime, timezone

import pytest
import pytest_asyncio
from botocore.exceptions import ClientError
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor, SpanExportResult
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from telegram_book_ingest import db, pipeline
from telegram_book_ingest.book_cards_client import BookCardsError
from telegram_book_ingest.filter import Attachment, MessageLike
from telegram_book_ingest.publisher import BookPublisher
from telegram_book_ingest.storage import BookStorage

pytestmark = pytest.mark.asyncio

DATE = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)


class _FakeCardsClient:
    """Фейк клиента book-cards: хранит карточки в памяти."""

    def __init__(self):
        self.cards: dict = {}
        self.created: list = []

    async def get_card(self, sha256):
        return self.cards.get(sha256)

    async def create_card(self, *, sha256, s3_key, size_bytes, mime_type, description=None, filename=None):
        self.cards[sha256] = {
            "sha256": sha256,
            "s3_key": s3_key,
            "size_bytes": size_bytes,
            "mime_type": mime_type,
            "description": description,
            "filename": filename,
        }
        self.created.append(sha256)
        return self.cards[sha256]


class _UnavailableCardsClient:
    """Фейк недоступного сервиса карточек: любой вызов бросает ошибку."""

    async def get_card(self, sha256):
        raise BookCardsError("сервис карточек недоступен")

    async def create_card(self, **kwargs):
        raise BookCardsError("сервис карточек недоступен")


class _FakeS3:
    """Фейк S3: хранит объекты и считает загрузки."""

    def __init__(self):
        self.objects: dict = {}
        self.uploaded: list = []

    def head_object(self, Bucket, Key):
        if Key not in self.objects:
            raise ClientError({"Error": {"Code": "404"}}, "HeadObject")
        return {}

    def upload_file(self, path, bucket, key):
        with open(path, "rb") as handle:
            self.objects[key] = handle.read()
        self.uploaded.append(key)


class _FakeSender:
    """Фейк отправителя брокера: собирает опубликованные сообщения."""

    def __init__(self):
        self.sent: list = []

    async def send(self, routing_key, body):
        self.sent.append((routing_key, body))


def _fixed_download(content: bytes):
    """Фейк загрузки: всегда отдаёт одни и те же байты."""

    def download(candidate):
        return [content]

    return download


@pytest_asyncio.fixture
async def session():
    """AsyncSession в откатываемой транзакции (как в test_db)."""
    url = os.environ.get("DATABASE_URL")
    if not url:
        pytest.skip("DATABASE_URL не задан — интеграционный тест пропущен")
    engine = create_async_engine(url)
    connection = await engine.connect()
    transaction = await connection.begin()
    session = AsyncSession(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        await session.close()
        await transaction.rollback()
        await connection.close()
        await engine.dispose()


def _components(max_mb=100):
    """Связка фейковых S3/брокера/карточек и настоящих storage/publisher."""
    s3 = _FakeS3()
    sender = _FakeSender()
    cards = _FakeCardsClient()
    return s3, sender, BookStorage(s3, "books", max_mb), BookPublisher(sender), cards


async def test_full_cycle_stores_records_and_publishes(session) -> None:
    """Полный цикл: книга сохранена в S3, зафиксирована в БД, событие опубликовано."""
    await db.get_or_create_dialog(session, dialog_id=1, kind="channel", title="Books")
    s3, sender, storage, publisher, cards = _components()
    message = MessageLike(caption="Название", date=DATE, attachments=[Attachment("book.epub", 1024, "epub")])

    result = await pipeline.process_message(
        message=message, dialog_id=1, dialog_title="Books", dialog_type="channel",
        message_id=10, download=_fixed_download(b"content"), storage=storage,
        session=session, publisher=publisher, cards_client=cards, max_size_mb=100,
    )

    assert (result.books, result.published, result.skipped) == (1, 1, False)
    assert len(s3.uploaded) == 1
    assert len(sender.sent) == 1
    assert len(cards.created) == 1  # карточка книги создана через REST API
    assert await db.is_message_processed(session, 1, 10)


async def test_caption_passed_as_card_description(session) -> None:
    """Текст сообщения передаётся как описание книги в карточку book-cards."""
    await db.get_or_create_dialog(session, dialog_id=4, kind="channel", title="Books")
    s3, sender, storage, publisher, cards = _components()
    message = MessageLike(
        caption="Описание книги из сообщения",
        date=DATE,
        attachments=[Attachment("book.epub", 1024, "epub")],
    )

    await pipeline.process_message(
        message=message, dialog_id=4, dialog_title="Books", dialog_type="channel",
        message_id=40, download=_fixed_download(b"content"), storage=storage,
        session=session, publisher=publisher, cards_client=cards, max_size_mb=100,
    )

    assert len(cards.cards) == 1
    card = next(iter(cards.cards.values()))
    assert card["description"] == "Описание книги из сообщения"


async def test_filename_passed_to_card(session) -> None:
    """Имя исходного файла передаётся в карточку книги book-cards."""
    await db.get_or_create_dialog(session, dialog_id=5, kind="channel", title="Books")
    s3, sender, storage, publisher, cards = _components()
    message = MessageLike(
        caption="Описание",
        date=DATE,
        attachments=[Attachment("Изучаем Python.pdf", 2048, "application/pdf")],
    )

    await pipeline.process_message(
        message=message, dialog_id=5, dialog_title="Books", dialog_type="channel",
        message_id=50, download=_fixed_download(b"content"), storage=storage,
        session=session, publisher=publisher, cards_client=cards, max_size_mb=100,
    )

    card = next(iter(cards.cards.values()))
    assert card["filename"] == "Изучаем Python.pdf"


async def test_reprocess_does_not_redownload_or_republish(session) -> None:
    """Повторный проход по обработанному сообщению ничего не повторяет."""
    await db.get_or_create_dialog(session, dialog_id=2, kind="channel")
    s3, sender, storage, publisher, cards = _components()
    message = MessageLike(caption="x", date=DATE, attachments=[Attachment("book.epub", 1024, "epub")])
    kwargs = dict(
        message=message, dialog_id=2, dialog_title=None, dialog_type="channel",
        message_id=20, storage=storage, session=session, publisher=publisher,
        cards_client=cards, max_size_mb=100,
    )

    first = await pipeline.process_message(**kwargs, download=_fixed_download(b"content"))
    downloads: list = []

    def counting_download(candidate):
        downloads.append(candidate)
        return [b"content"]

    second = await pipeline.process_message(**kwargs, download=counting_download)

    assert first.books == 1
    assert (second.books, second.skipped) == (0, True)
    assert downloads == []  # файл не скачивался повторно
    assert len(sender.sent) == 1  # событие не публиковалось повторно


async def test_multiple_books_in_one_message(session) -> None:
    """Две книги одного сообщения дают две записи и две публикации."""
    await db.get_or_create_dialog(session, dialog_id=3, kind="channel")
    s3, sender, storage, publisher, cards = _components()
    message = MessageLike(
        caption="x", date=DATE,
        attachments=[Attachment("one.epub", 1024, "epub"), Attachment("two.pdf", 2048, "pdf")],
    )

    def download(candidate):
        return [candidate.filename.encode()]

    result = await pipeline.process_message(
        message=message, dialog_id=3, dialog_title=None, dialog_type="channel",
        message_id=30, download=download, storage=storage, session=session,
        publisher=publisher, cards_client=cards, max_size_mb=100,
    )

    assert (result.books, result.published) == (2, 2)
    assert len(s3.uploaded) == 2
    assert len(sender.sent) == 2
    assert len(cards.created) == 2


async def test_oversized_file_skipped_with_cursor_advance(session) -> None:
    """Файл больше лимита пропускается, но курсор диалога сдвигается."""
    await db.get_or_create_dialog(session, dialog_id=4, kind="channel")
    s3, sender, storage, publisher, cards = _components(max_mb=1)
    message = MessageLike(caption="x", date=DATE, attachments=[Attachment("big.epub", 2 * 1024 * 1024, "epub")])

    result = await pipeline.process_message(
        message=message, dialog_id=4, dialog_title=None, dialog_type="channel",
        message_id=40, download=_fixed_download(b"x"), storage=storage,
        session=session, publisher=publisher, cards_client=cards, max_size_mb=1,
    )

    assert result.books == 0
    assert s3.uploaded == []
    assert sender.sent == []
    assert cards.created == []  # карточка не создавалась: файл отсеян по лимиту
    assert await db.get_cursor(session, 4) == DATE


async def test_cards_service_unavailable_does_not_advance_cursor(session) -> None:
    """Недоступность сервиса карточек не фиксирует сообщение и не двигает курсор."""
    await db.get_or_create_dialog(session, dialog_id=5, kind="channel")
    s3, sender, storage, publisher, _ = _components()
    message = MessageLike(caption="x", date=DATE, attachments=[Attachment("book.epub", 1024, "epub")])

    with pytest.raises(BookCardsError):
        await pipeline.process_message(
            message=message, dialog_id=5, dialog_title=None, dialog_type="channel",
            message_id=50, download=_fixed_download(b"content"), storage=storage,
            session=session, publisher=publisher,
            cards_client=_UnavailableCardsClient(), max_size_mb=100,
        )

    assert not await db.is_message_processed(session, 5, 50)
    assert await db.get_cursor(session, 5) is None


class _CapturingExporter:
    """Экспортёр, собирающий завершённые спаны в память (для проверки трасс)."""

    def __init__(self):
        self.spans: list = []

    def export(self, spans):
        self.spans.extend(spans)
        return SpanExportResult.SUCCESS

    def shutdown(self):
        pass

    def force_flush(self, timeout_millis=30000):
        return True


async def test_root_span_created_per_book(session, monkeypatch) -> None:
    """Конвейер создаёт корневой спан импорта на книгу с атрибутом SHA-256."""
    exporter = _CapturingExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    # Подменяем трейсер конвейера на локальный провайдер с перехватом спанов
    monkeypatch.setattr(pipeline, "get_tracer", lambda: provider.get_tracer("test"))

    await db.get_or_create_dialog(session, dialog_id=6, kind="channel")
    s3, sender, storage, publisher, cards = _components()
    message = MessageLike(caption="x", date=DATE, attachments=[Attachment("book.epub", 1024, "epub")])

    await pipeline.process_message(
        message=message, dialog_id=6, dialog_title=None, dialog_type="channel",
        message_id=60, download=_fixed_download(b"content"), storage=storage,
        session=session, publisher=publisher, cards_client=cards, max_size_mb=100,
    )

    book_spans = [s for s in exporter.spans if s.name == "ingest-book"]
    assert len(book_spans) == 1  # корневой спан на каждую книгу
    assert book_spans[0].attributes["book.sha256"]  # атрибут SHA-256 установлен
    assert book_spans[0].attributes["dialog.id"] == 6
    assert book_spans[0].attributes["message.id"] == 60