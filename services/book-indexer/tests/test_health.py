"""Тесты health-эндпоинтов: liveness и readiness."""

from fastapi.testclient import TestClient

from book_indexer.health import create_health_app


def _client(
    rabbitmq_ok=True, s3_ok=True, qdrant_ok=True, model_ok=True
) -> TestClient:
    """TestClient с настраиваемыми проверками внешних ресурсов."""

    async def ok():
        return True

    async def fail():
        return False

    checks = {
        "rabbitmq": ok if rabbitmq_ok else fail,
        "s3": ok if s3_ok else fail,
        "qdrant": ok if qdrant_ok else fail,
        "model": ok if model_ok else fail,
    }
    return TestClient(create_health_app(checks))


def test_liveness_alive_without_external_checks() -> None:
    """liveness отвечает 200 и не зависит от состояния ресурсов."""
    client = _client(rabbitmq_ok=False, s3_ok=False, qdrant_ok=False, model_ok=False)

    response = client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "alive"}


def test_readiness_ready_when_all_resources_up() -> None:
    """readiness 200, когда все ресурсы доступны."""
    client = _client()

    response = client.get("/readyz")

    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


def test_readiness_not_ready_names_unavailable_resource() -> None:
    """readiness 503 и указывает, какой ресурс недоступен."""
    client = _client(qdrant_ok=False)

    response = client.get("/readyz")

    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "not_ready"
    assert body["unavailable"] == ["qdrant"]


def test_readiness_lists_all_unavailable_resources() -> None:
    """readiness перечисляет все недоступные ресурсы."""
    client = _client(s3_ok=False, model_ok=False)

    response = client.get("/readyz")

    assert response.status_code == 503
    assert response.json()["unavailable"] == ["s3", "model"]
