"""Тесты HTTP-клиента book-cards (best-effort fallback-название карточки)."""

import pytest

from book_metadata.cards_client import BookCardsClient

pytestmark = pytest.mark.asyncio

SHA = "a" * 64
BASE = "http://book-cards:8081"


class FakeResponse:
    """Заглушка httpx.Response: код статуса и тело JSON."""

    def __init__(self, status_code: int, json_data: dict | None = None):
        self.status_code = status_code
        self._json = json_data if json_data is not None else {}

    def json(self) -> dict:
        return self._json


class FakeHttpClient:
    """Заглушка httpx.AsyncClient: отдаёт заданный ответ или бросает ошибку."""

    def __init__(self, response: FakeResponse | None = None, error: Exception | None = None):
        self._response = response
        self._error = error
        self.requests: list[str] = []

    async def get(self, url: str):
        self.requests.append(url)
        if self._error is not None:
            raise self._error
        return self._response

    async def aclose(self) -> None:
        pass


def _client(http_client) -> BookCardsClient:
    return BookCardsClient(BASE, http_client=http_client)


async def test_get_description_returns_description() -> None:
    """200 с description — возвращает описание; запрос идёт по верному URL."""
    http = FakeHttpClient(response=FakeResponse(200, {"sha256": SHA, "description": "Название"}))
    client = _client(http)

    assert await client.get_description(SHA) == "Название"
    assert http.requests == [f"{BASE}/v1/books/{SHA}"]


async def test_get_description_none_on_404() -> None:
    """404 (карты нет) — None, без исключения."""
    client = _client(FakeHttpClient(response=FakeResponse(404)))
    assert await client.get_description(SHA) is None


async def test_get_description_none_on_unexpected_code() -> None:
    """Неожиданный код (500) — None."""
    client = _client(FakeHttpClient(response=FakeResponse(500)))
    assert await client.get_description(SHA) is None


async def test_get_description_none_on_network_error() -> None:
    """Сетевой сбой — None (best-effort, обработка не падает)."""
    client = _client(FakeHttpClient(error=ConnectionError("book-cards down")))
    assert await client.get_description(SHA) is None


async def test_get_description_none_when_field_absent() -> None:
    """200 без поля description — None."""
    client = _client(FakeHttpClient(response=FakeResponse(200, {"sha256": SHA})))
    assert await client.get_description(SHA) is None


async def test_aclose_closes_client() -> None:
    """aclose проксируется в underlying-клиент."""
    http = FakeHttpClient()
    await _client(http).aclose()  # не должно бросать