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


async def test_list_books_single_page() -> None:
    """Меньше страницы карточек — один запрос, результат как есть."""

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/books"
        assert request.url.params["limit"] == "500"
        assert request.url.params["offset"] == "0"
        return httpx.Response(200, json=[{"sha256": SHA}, {"sha256": "b" * 64}])

    books = await _client(handler).list_books()
    assert len(books) == 2


async def test_list_books_paginates_until_short_page() -> None:
    """Полная страница запрашивает следующую; короткий/пустой — стоп."""
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        offset = int(request.url.params["offset"])
        calls.append(offset)
        # Первая страница полная (500) — клиент должен запросить offset=500;
        # вторая короткая (1) — останавливаемся.
        if offset == 0:
            return httpx.Response(200, json=[{"sha256": str(i)} for i in range(500)])
        return httpx.Response(200, json=[{"sha256": "last"}])

    books = await _client(handler).list_books()
    assert calls == [0, 500]
    assert len(books) == 501
    assert books[-1]["sha256"] == "last"


async def test_list_books_error_raises() -> None:
    """Ошибка страницы приводит к BookCardsError."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500)

    with pytest.raises(BookCardsError):
        await _client(handler).list_books()
