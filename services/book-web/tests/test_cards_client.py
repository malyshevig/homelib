"""Юнит-тесты клиента book-cards с подменой транспорта."""

import httpx
import pytest

from book_web.cards_client import BookCardsClient, BookCardsError

pytestmark = pytest.mark.asyncio

SHA = "a" * 64


def _client(handler) -> BookCardsClient:
    """Клиент с MockTransport, обрабатываемым заданным handler."""
    http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return BookCardsClient("http://book-cards", http_client=http_client)


async def test_get_card_success() -> None:
    """Успешное чтение возвращает карточку (s3_key, mime_type)."""

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == f"/v1/books/{SHA}"
        return httpx.Response(200, json={"sha256": SHA, "s3_key": f"books/{SHA}.pdf", "mime_type": "application/pdf"})

    card = await _client(handler).get_card(SHA)
    assert card["s3_key"] == f"books/{SHA}.pdf"
    assert card["mime_type"] == "application/pdf"


async def test_get_card_not_found_returns_none() -> None:
    """404 трактуется как отсутствие карточки (None)."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404)

    assert await _client(handler).get_card(SHA) is None


async def test_get_card_unexpected_code_raises() -> None:
    """Unexpected код приводит к BookCardsError."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500)

    with pytest.raises(BookCardsError):
        await _client(handler).get_card(SHA)


async def test_get_card_network_error_raises() -> None:
    """Сетевой сбой пробрасывается как есть (httpx)."""

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    with pytest.raises(httpx.ConnectError):
        await _client(handler).get_card(SHA)
