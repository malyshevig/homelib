"""Тесты клиента эмбеддингов: успех, батчи, повторы при 429 и сетевом сбое."""

import json

import httpx
import pytest

from book_indexer.embeddings import EmbeddingsClient, backoff

_URL = "http://model.local/v1"


def _mock_client(handler) -> httpx.AsyncClient:
    """httpx-клиент с подменой транспорта — без реальных сетевых вызовов."""
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def _ok_response(texts: list[str]) -> httpx.Response:
    """Успешный ответ OpenAI-совместимого API для батча текстов."""
    data = [
        {"object": "embedding", "index": index, "embedding": [float(index), 1.0]}
        for index in range(len(texts))
    ]
    return httpx.Response(200, json={"data": data})


def _make_client(handler, *, batch_size=32, max_attempts=5, sleeps=None):
    """Клиент с mock-транспортом и записывающей заглушкой sleep."""
    if sleeps is None:
        sleeps = []

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    client = EmbeddingsClient(
        _URL,
        "BAAI/bge-m3",
        batch_size=batch_size,
        max_attempts=max_attempts,
        sleep=fake_sleep,
        client=_mock_client(handler),
    )
    return client, sleeps


@pytest.mark.asyncio
async def test_embed_success_single_batch() -> None:
    """Успешный запрос: эмбеддинги возвращаются в порядке входных текстов."""
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        texts = json.loads(request.content)["input"]
        return _ok_response(texts)

    client, _ = _make_client(handler)
    vectors = await client.embed(["первый", "второй"])
    assert vectors == [[0.0, 1.0], [1.0, 1.0]]
    assert len(requests) == 1
    assert str(requests[0].url) == f"{_URL}/embeddings"


@pytest.mark.asyncio
async def test_embed_splits_into_batches() -> None:
    """Тексты режутся на батчи по batch_size; порядок результатов сохранён."""
    batch_sizes: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        texts = json.loads(request.content)["input"]
        batch_sizes.append(len(texts))
        return _ok_response(texts)

    client, _ = _make_client(handler, batch_size=2)
    vectors = await client.embed(["a", "b", "c", "d", "e"])
    assert batch_sizes == [2, 2, 1]
    assert len(vectors) == 5


@pytest.mark.asyncio
async def test_embed_retries_on_429() -> None:
    """Ответ 429 повторяется; после успешного ответа backoff учтён."""
    attempts = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        attempts["count"] += 1
        if attempts["count"] == 1:
            return httpx.Response(429)
        texts = json.loads(request.content)["input"]
        return _ok_response(texts)

    client, sleeps = _make_client(handler)
    vectors = await client.embed(["текст"])
    assert vectors == [[0.0, 1.0]]
    assert attempts["count"] == 2
    assert sleeps == [backoff(1)]


@pytest.mark.asyncio
async def test_embed_retries_on_network_error() -> None:
    """Сетевой сбой повторяется в пределах попыток."""
    attempts = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        attempts["count"] += 1
        if attempts["count"] < 3:
            raise httpx.ConnectError("соединение отклонено", request=request)
        texts = json.loads(request.content)["input"]
        return _ok_response(texts)

    client, sleeps = _make_client(handler)
    vectors = await client.embed(["текст"])
    assert vectors == [[0.0, 1.0]]
    assert attempts["count"] == 3
    assert sleeps == [backoff(1), backoff(2)]


@pytest.mark.asyncio
async def test_embed_raises_after_attempts_exhausted() -> None:
    """После исчерпания попыток ошибка пробрасывается наверх."""
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429)

    client, sleeps = _make_client(handler, max_attempts=3)
    with pytest.raises(Exception):
        await client.embed(["текст"])
    assert len(sleeps) == 2  # backoff только между попытками


@pytest.mark.asyncio
async def test_embed_does_not_retry_server_error() -> None:
    """5xx — не временный сбой модели, повтор не выполняется."""
    attempts = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        attempts["count"] += 1
        return httpx.Response(500)

    client, sleeps = _make_client(handler)
    with pytest.raises(httpx.HTTPStatusError):
        await client.embed(["текст"])
    assert attempts["count"] == 1
    assert sleeps == []


@pytest.mark.asyncio
async def test_check_available() -> None:
    """check_available: 200 на /models — доступен, ошибка — нет."""
    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == f"{_URL}/models":
            return httpx.Response(200)
        return httpx.Response(404)

    client, _ = _make_client(handler)
    assert await client.check_available() is True

    def failing_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("недоступно", request=request)

    failing_client, _ = _make_client(failing_handler)
    assert await failing_client.check_available() is False
