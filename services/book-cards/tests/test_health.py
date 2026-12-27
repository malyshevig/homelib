"""Тесты health-эндпоинтов: liveness и readiness с проверкой базы."""

import httpx
import pytest

from book_cards.app import create_app
from book_cards.config import Settings

pytestmark = pytest.mark.asyncio


async def test_liveness_alive(client: httpx.AsyncClient) -> None:
    """liveness отвечает 200 и не зависит от состояния базы."""
    response = await client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "alive"}


async def test_readiness_ready_when_database_up(client: httpx.AsyncClient) -> None:
    """readiness 200, когда база доступна."""
    response = await client.get("/readyz")

    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


async def test_readiness_not_ready_when_database_down() -> None:
    """readiness 503 и указывает недоступный ресурс, когда база недоступна."""
    settings = Settings(
        database_url="postgresql+asyncpg://u:p@127.0.0.1:1/nodb", _env_file=None
    )
    app = create_app(settings)
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
        response = await ac.get("/readyz")

    assert response.status_code == 503
    body = response.json()
    assert body["detail"]["status"] == "not_ready"
    assert body["detail"]["unavailable"] == ["postgres"]