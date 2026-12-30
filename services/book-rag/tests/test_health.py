"""Тесты health-эндпоинтов: liveness и readiness."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from book_rag.health import add_health_routes


def _client(book_search_ok=True, model_ok=True) -> TestClient:
    """TestClient с настраиваемыми проверками ресурсов."""

    async def ok():
        return True

    async def fail():
        return False

    checks = {
        "book_search": ok if book_search_ok else fail,
        "model": ok if model_ok else fail,
    }
    app = FastAPI()
    add_health_routes(app, checks)
    return TestClient(app)


def test_liveness_alive_without_external_checks() -> None:
    """liveness отвечает 200 и не зависит от состояния ресурсов."""
    client = _client(book_search_ok=False, model_ok=False)

    response = client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "alive"}


def test_readiness_ready_when_all_resources_up() -> None:
    """readiness 200, когда book-search и модель доступны."""
    client = _client()

    response = client.get("/readyz")

    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


def test_readiness_not_ready_names_unavailable_resource() -> None:
    """readiness 503 и указывает на недоступный ресурс."""
    client = _client(model_ok=False)

    response = client.get("/readyz")

    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "not_ready"
    assert body["unavailable"] == ["model"]


def test_readiness_lists_all_unavailable_resources() -> None:
    """readiness перечисляет все недоступные ресурсы."""
    client = _client(book_search_ok=False, model_ok=False)

    response = client.get("/readyz")

    assert response.status_code == 503
    assert response.json()["unavailable"] == ["book_search", "model"]
