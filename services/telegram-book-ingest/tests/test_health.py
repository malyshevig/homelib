"""Тесты health-эндпоинтов: liveness и readiness."""

from fastapi.testclient import TestClient

from telegram_book_ingest.health import create_health_app


def _client(db_ok: bool = True, s3_ok: bool = True, broker_ok: bool = True) -> TestClient:
    """TestClient с настраиваемыми проверками ресурсов."""

    async def ok():
        return True

    async def fail():
        return False

    checks = {
        "postgres": ok if db_ok else fail,
        "s3": ok if s3_ok else fail,
        "broker": ok if broker_ok else fail,
    }
    return TestClient(create_health_app(checks))


def test_liveness_alive_without_external_checks() -> None:
    """liveness отвечает 200 и не зависит от состояния ресурсов."""
    client = _client(db_ok=False, s3_ok=False, broker_ok=False)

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
    client = _client(s3_ok=False)

    response = client.get("/readyz")

    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "not_ready"
    assert body["unavailable"] == ["s3"]