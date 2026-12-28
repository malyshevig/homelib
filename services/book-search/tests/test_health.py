"""Тесты health-эндпоинтов: liveness и readiness."""

from fastapi.testclient import TestClient

from book_search.api import create_app


class FakeStore:
    """Фейковое хранилище Qdrant с настраиваемой доступностью."""

    def __init__(self, ping_ok=True, exists=True):
        self._ping_ok = ping_ok
        self._exists = exists

    async def ping(self):
        return self._ping_ok

    async def collection_exists(self):
        return self._exists

    async def search(self, query_vector, top_k):
        return []


class FakeEmbeddings:
    """Фейковый клиент эмбеддингов с настраиваемой доступностью."""

    def __init__(self, available=True):
        self._available = available

    async def check_available(self):
        return self._available

    async def embed(self, text):
        return [0.1]


def _client(store=None, embeddings=None) -> TestClient:
    """TestClient с настраиваемыми проверками ресурсов."""
    return TestClient(
        create_app(store or FakeStore(), embeddings or FakeEmbeddings())
    )


def test_liveness_alive_without_external_checks() -> None:
    """liveness отвечает 200 и не зависит от состояния ресурсов."""
    client = _client(
        store=FakeStore(ping_ok=False), embeddings=FakeEmbeddings(available=False)
    )

    response = client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "alive"}


def test_readiness_ready_when_all_resources_up() -> None:
    """readiness 200, когда bge-m3 и Qdrant доступны."""
    client = _client()

    response = client.get("/readyz")

    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


def test_readiness_not_ready_when_model_down() -> None:
    """readiness 503 и указывает на недоступную модель."""
    client = _client(embeddings=FakeEmbeddings(available=False))

    response = client.get("/readyz")

    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "not_ready"
    assert body["unavailable"] == ["model"]


def test_readiness_not_ready_when_qdrant_down() -> None:
    """readiness 503, когда Qdrant недоступен."""
    client = _client(store=FakeStore(ping_ok=False))

    response = client.get("/readyz")

    assert response.status_code == 503
    assert response.json()["unavailable"] == ["qdrant"]


def test_readiness_not_ready_when_collection_missing() -> None:
    """readiness 503, когда коллекции нет (даже если сервер отвечает)."""
    client = _client(store=FakeStore(exists=False))

    response = client.get("/readyz")

    assert response.status_code == 503
    assert response.json()["unavailable"] == ["qdrant"]
