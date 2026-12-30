"""Health-эндпоинты сервиса: liveness и readiness.

liveness (``/healthz``) не трогает внешние ресурсы — отвечает, пока процесс жив.
readiness (``/readyz``) проверяет book-search и модель Qwen; если хотя бы один
ресурс недоступен, возвращается 503 со списком недоступных. Эндпоинты живут в
том же приложении, что и ``/ask`` (один порт).
"""

import asyncio
from typing import Awaitable, Callable, Mapping

from fastapi import FastAPI
from fastapi.responses import JSONResponse

# Проверка доступности ресурса: True — доступен
HealthCheck = Callable[[], Awaitable[bool]]


def add_health_routes(app: FastAPI, checks: Mapping[str, HealthCheck]) -> None:
    """Регистрирует ``/healthz`` и ``/readyz`` в приложении.

    ``checks`` — именованные асинхронные проверки; readiness опрашивает их все
    и сообщает, какие ресурсы недоступны.
    """

    @app.get("/healthz")
    async def liveness() -> dict:
        return {"status": "alive"}

    @app.get("/readyz")
    async def readiness():
        names = list(checks)
        results = await asyncio.gather(*(checks[name]() for name in names))
        unavailable = [name for name, ok in zip(names, results) if not ok]
        if unavailable:
            return JSONResponse(
                status_code=503,
                content={"status": "not_ready", "unavailable": unavailable},
            )
        return {"status": "ready"}
