"""Юнит-тесты клиента сервиса карточек книг с подменой транспорта."""

import json

import httpx
import pytest

from telegram_book_ingest.book_cards_client import BookCardsClient, BookCardsError

pytestmark = pytest.mark.asyncio

SHA = "a" * 64


def _client(handler) -> BookCardsClient:
    """Клиент с MockTransport, обрабатываемым заданным handler."""
    http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return BookCardsClient("http://book-cards", http_client=http_client)


async def test_get_card_success() -> None:
    """Успешное чтение возвращает данные карточки."""

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == f"/v1/books/{SHA}"
        return httpx.Response(200, json={"sha256": SHA, "s3_key": "books/a.epub"})

    card = await _client(handler).get_card(SHA)

    assert card["sha256"] == SHA


async def test_get_card_not_found_returns_none() -> None:
    """404 при чтении трактуется как отсутствие карточки (None)."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404)

    assert await _client(handler).get_card(SHA) is None


async def test_get_card_unavailable_raises() -> None:
    """Сетевой сбой при чтении приводит к BookCardsError."""

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    with pytest.raises(BookCardsError):
        await _client(handler).get_card(SHA)


async def test_create_card_success() -> None:
    """Создание карточки возвращает её данные."""

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/books"
        return httpx.Response(201, json={"sha256": SHA})

    card = await _client(handler).create_card(
        sha256=SHA, s3_key="books/a.epub", size_bytes=10, mime_type=None
    )

    assert card["sha256"] == SHA


async def test_create_card_sends_description() -> None:
    """Описание книги включается в payload создания карточки."""
    sent: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        sent.update(json.loads(request.content))
        return httpx.Response(201, json={"sha256": SHA})

    await _client(handler).create_card(
        sha256=SHA,
        s3_key="books/a.epub",
        size_bytes=10,
        mime_type=None,
        description="Текст сообщения Telegram",
    )

    assert sent["description"] == "Текст сообщения Telegram"


async def test_create_card_description_optional() -> None:
    """Без описания в payload передаётся description=None."""
    sent: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        sent.update(json.loads(request.content))
        return httpx.Response(201, json={"sha256": SHA})

    await _client(handler).create_card(
        sha256=SHA, s3_key="books/a.epub", size_bytes=10, mime_type=None
    )

    assert sent["description"] is None


async def test_create_card_duplicate_returns_200() -> None:
    """Повторный SHA-256 (200) считается успехом наравне с 201."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"sha256": SHA})

    card = await _client(handler).create_card(
        sha256=SHA, s3_key="books/a.epub", size_bytes=10, mime_type=None
    )

    assert card["sha256"] == SHA


async def test_create_card_unexpected_code_raises() -> None:
    """Unexpected код при создании приводит к BookCardsError."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500)

    with pytest.raises(BookCardsError):
        await _client(handler).create_card(
            sha256=SHA, s3_key="books/a.epub", size_bytes=10, mime_type=None
        )