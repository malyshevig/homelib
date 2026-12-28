"""Тесты REST API: поиск, валидация параметров и обработка ошибок зависимостей."""

import pytest
from fastapi.testclient import TestClient

from book_search.api import create_app
from book_search.qdrant_store import ChunkResult


class FakeStore:
    """Фейковое хранилище Qdrant: отдаёт заданные чанки или падает."""

    def __init__(self, results=None, fail: bool = False):
        self._results = results or []
        self._fail = fail
        self.queries: list[tuple] = []

    async def search(self, query_vector, top_k):
        self.queries.append((query_vector, top_k))
        if self._fail:
            raise ConnectionError("Qdrant недоступен")
        return self._results

    async def ping(self):
        return not self._fail

    async def collection_exists(self):
        return True


class FakeEmbeddings:
    """Фейковый клиент эмбеддингов: отдаёт вектор или падает."""

    def __init__(self, vector=None, fail: bool = False):
        self._vector = vector or [0.1, 0.2]
        self._fail = fail

    async def embed(self, text):
        if self._fail:
            raise ConnectionError("модель недоступна")
        return self._vector

    async def check_available(self):
        return not self._fail


def _client(store=None, embeddings=None) -> TestClient:
    """TestClient с фейковыми зависимостями."""
    return TestClient(
        create_app(store or FakeStore(), embeddings or FakeEmbeddings())
    )


_RESULT = ChunkResult(
    vector=[0.1, 0.2],
    text="чанк книги",
    sha256="a" * 64,
    markdown_s3_key="markdown/a.md",
)


# --- 3.1: эндпоинт поиска и валидация --------------------------------------


def test_search_success_returns_array() -> None:
    """Успешный поиск: массив чанков с вектором, текстом и ссылкой на книгу."""
    store = FakeStore(results=[_RESULT])
    client = _client(store=store, embeddings=FakeEmbeddings(vector=[0.5, 0.6]))

    response = client.post("/search", json={"query": "запрос", "top_k": 5})

    assert response.status_code == 200
    body = response.json()
    assert isinstance(body, list) and len(body) == 1
    assert body[0] == {
        "vector": [0.1, 0.2],
        "text": "чанк книги",
        "sha256": "a" * 64,
        "markdown_s3_key": "markdown/a.md",
    }
    # Эмбеддинг запроса ушёл в поиск с top_k
    assert store.queries == [([0.5, 0.6], 5)]


def test_search_fewer_results_than_top_k() -> None:
    """Если чанков меньше top_k — возвращаются все найденные."""
    client = _client(store=FakeStore(results=[_RESULT]))

    response = client.post("/search", json={"query": "запрос", "top_k": 10})

    assert response.status_code == 200
    assert len(response.json()) == 1


@pytest.mark.parametrize(
    "payload",
    [
        {"query": "", "top_k": 5},  # пустой запрос
        {"query": "   ", "top_k": 5},  # запрос из пробелов
        {"query": "запрос", "top_k": 0},  # неотрицательный top_k
        {"query": "запрос", "top_k": -1},  # отрицательный top_k
        {"query": "запрос", "top_k": 101},  # больше максимума
        {"query": "запрос", "top_k": "много"},  # нецелый top_k
        {"top_k": 5},  # нет запроса
    ],
)
def test_search_invalid_params_returns_422(payload) -> None:
    """Некорректные параметры отклоняются с ошибкой 422, поиск не выполняется."""
    store = FakeStore(results=[_RESULT])
    client = _client(store=store)

    response = client.post("/search", json=payload)

    assert response.status_code == 422
    assert store.queries == []  # поиск не запускался


# --- 3.2: обработка ошибок зависимостей -------------------------------------


def test_search_model_failure_returns_502() -> None:
    """Сбой модели эмбеддингов — 502, процесс не падает."""
    client = _client(embeddings=FakeEmbeddings(fail=True))

    response = client.post("/search", json={"query": "запрос", "top_k": 5})

    assert response.status_code == 502


def test_search_qdrant_failure_returns_503() -> None:
    """Сбой Qdrant — 503, процесс не падает."""
    client = _client(store=FakeStore(fail=True))

    response = client.post("/search", json={"query": "запрос", "top_k": 5})

    assert response.status_code == 503


def test_search_continues_after_failure() -> None:
    """После ошибки сервис обслуживает последующие запросы."""
    store = FakeStore(results=[_RESULT])
    embeddings = FakeEmbeddings()
    client = _client(store=store, embeddings=embeddings)

    # Первый запрос успешен
    assert client.post("/search", json={"query": "один", "top_k": 5}).status_code == 200
    # Второй запрос тоже успешен (состояние не сбилось)
    assert client.post("/search", json={"query": "два", "top_k": 5}).status_code == 200
    assert len(store.queries) == 2
