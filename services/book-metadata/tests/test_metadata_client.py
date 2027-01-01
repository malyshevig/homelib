"""Тесты HTTP-клиента REST-сервиса метаданных по ISBN."""

import pytest

from book_metadata.metadata_client import MetadataClient, MetadataServiceError

pytestmark = pytest.mark.asyncio

ISBN = "9780306406157"
BASE = "http://metadata:8025"

BOOK_INFO = {
    "isbn": ISBN,
    "title": "Error-correction coding",
    "authors": ["George C. Clark"],
    "publisher": "Plenum Press",
    "year": 1981,
    "description": None,
    "cover_url": None,
    "language": None,
    "source": "isbnlib",
}


class FakeResponse:
    """Заглушка httpx.Response: код статуса и тело JSON."""

    def __init__(self, status_code: int, json_data: dict | None = None):
        self.status_code = status_code
        self._json = json_data if json_data is not None else {}

    def json(self) -> dict:
        return self._json


class FakeHttpClient:
    """Заглушка httpx.AsyncClient: по очереди отдаёт исходы (ответ или ошибка)."""

    def __init__(self, outcomes: list):
        self._outcomes = list(outcomes)
        self.requests: list[str] = []

    async def get(self, url: str):
        self.requests.append(url)
        outcome = self._outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    async def aclose(self) -> None:
        pass


def _client(http_client) -> MetadataClient:
    return MetadataClient(BASE, http_client=http_client)


def _sleeper(slept: list):
    async def sleep(seconds: float) -> None:
        slept.append(seconds)

    return sleep


async def test_fetch_metadata_success() -> None:
    """200 с BookInfo — (метаданные, source); запрос по верному URL."""
    http = FakeHttpClient([FakeResponse(200, BOOK_INFO)])
    result = await _client(http).fetch_metadata(ISBN)

    assert result is not None
    meta, source = result
    assert source == "isbnlib"
    assert meta == {
        "title": "Error-correction coding",
        "authors": ["George C. Clark"],
        "publisher": "Plenum Press",
        "year": 1981,
        "description": None,
        "cover_url": None,
    }
    assert http.requests == [f"{BASE}/api/v1/books/{ISBN}"]


async def test_fetch_metadata_source_llm() -> None:
    """200 с source=llm — source проброшен из ответа."""
    info = dict(BOOK_INFO, source="llm")
    result = await _client(FakeHttpClient([FakeResponse(200, info)])).fetch_metadata(ISBN)
    assert result is not None
    assert result[1] == "llm"


async def test_fetch_metadata_none_on_400() -> None:
    """400 (некорректный ISBN) — None, без повторов."""
    http = FakeHttpClient([FakeResponse(400)])
    assert await _client(http).fetch_metadata(ISBN) is None
    assert len(http.requests) == 1


async def test_fetch_metadata_none_on_404() -> None:
    """404 (книга не найдена) — None, без повторов."""
    http = FakeHttpClient([FakeResponse(404)])
    assert await _client(http).fetch_metadata(ISBN) is None
    assert len(http.requests) == 1


async def test_fetch_metadata_retries_then_succeeds() -> None:
    """Сетевой сбой затем успех — повтор со backoff, метаданные получены."""
    slept: list = []
    http = FakeHttpClient([ConnectionError("down"), FakeResponse(200, BOOK_INFO)])
    result = await _client(http).fetch_metadata(ISBN, sleep=_sleeper(slept))

    assert result is not None
    assert len(http.requests) == 2
    assert len(slept) == 1  # одна задержка между попытками


async def test_fetch_metadata_retries_on_5xx_then_succeeds() -> None:
    """5xx — временный сбой, повтор; затем успех."""
    http = FakeHttpClient([FakeResponse(503), FakeResponse(200, BOOK_INFO)])
    result = await _client(http).fetch_metadata(ISBN, sleep=_sleeper([]))
    assert result is not None


async def test_fetch_metadata_raises_after_max_attempts() -> None:
    """Все попытки с сетевым сбоем — проброс последней ошибки."""
    http = FakeHttpClient([ConnectionError("down")] * 5)
    with pytest.raises(ConnectionError):
        await _client(http).fetch_metadata(ISBN, sleep=_sleeper([]))
    assert len(http.requests) == 5


async def test_fetch_metadata_raises_on_5xx_after_max_attempts() -> None:
    """Все попытки с 5xx — MetadataServiceError."""
    http = FakeHttpClient([FakeResponse(500)] * 3)
    with pytest.raises(MetadataServiceError):
        await _client(http).fetch_metadata(ISBN, max_attempts=3, sleep=_sleeper([]))
    assert len(http.requests) == 3


async def test_aclose_closes_client() -> None:
    """aclose проксируется в underlying-клиент."""
    await _client(FakeHttpClient([])).aclose()  # не должно бросать