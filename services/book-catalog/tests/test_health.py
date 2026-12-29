"""Тесты health-эндпоинтов: liveness и readiness."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from book_catalog.health import add_health_routes


def _client(opensearch_ok=True, rabbitmq_ok=True) -> TestClient:
    """TestClient с настраиваемыми проверками ресурсов."""

    async def ok():
        return True

    async def fail():
        return False

    checks = {
        "opensearch": ok if opensearch_ok else fail,
        "rabbitmq": ok if rabbitmq_ok else fail,
    }
    app = FastAPI()
    add_health_routes(app, checks)
    return TestClient(app)


def test_liveness_alive_without_external_checks() -> None:
    """liveness отвечает 200 и не зависит от состояния ресурсов."""
    client = _client(opensearch_ok=False, rabbitmq_ok=False)

    response = client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "alive"}


def test_readiness_ready_when_all_resources_up() -> None:
    """readiness 200, когда OpenSearch и RabbitMQ доступны."""
    client = _client()

    response = client.get("/readyz")

    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


def test_readiness_not_ready_when_opensearch_down() -> None:
    """readiness 503 и указывает на недоступный OpenSearch."""
    client = _client(opensearch_ok=False)

    response = client.get("/readyz")

    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "not_ready"
    assert body["unavailable"] == ["opensearch"]


def test_readiness_not_ready_when_rabbitmq_down() -> None:
    """readiness 503, когда RabbitMQ недоступен."""
    client = _client(rabbitmq_ok=False)

    response = client.get("/readyz")

    assert response.status_code == 503
    assert response.json()["unavailable"] == ["rabbitmq"]


def test_readiness_lists_all_unavailable_resources() -> None:
    """readiness перечисляет все недоступные ресурсы."""
    client = _client(opensearch_ok=False, rabbitmq_ok=False)

    response = client.get("/readyz")

    assert response.status_code == 503
    assert response.json()["unavailable"] == ["opensearch", "rabbitmq"]
