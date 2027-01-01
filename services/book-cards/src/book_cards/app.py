"""FastAPI-приложение сервиса book-cards.

Совмещает REST API карточек книг (``/v1/books``) и health-эндпоинты
(``/healthz``, ``/readyz``) в одном приложении: сервис целиком является
веб-сервисом, поэтому отдельный health-порт не требуется.
"""

import logging
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Query, Response
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from book_cards import repository
from book_cards.config import Settings
from book_cards.schemas import BookCardCreate, BookCardRead, BookCardUpdate

logger = logging.getLogger(__name__)


async def _check_database(engine) -> bool:
    """PostgreSQL доступен: лёгкий запрос SELECT 1."""
    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
        return True
    except Exception:  # noqa: BLE001 — недоступность БД = not ready
        return False


def create_app(settings: Settings | None = None) -> FastAPI:
    """Создаёт FastAPI-приложение карточек книг с health-эндпоинтами."""
    settings = settings or Settings()
    engine = create_async_engine(settings.database_url)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        yield
        await engine.dispose()

    app = FastAPI(title="book-cards", lifespan=lifespan)

    async def get_session():
        async with session_factory() as session:
            yield session

    SessionDep = Annotated[AsyncSession, Depends(get_session)]

    @app.post("/v1/books", response_model=BookCardRead)
    async def create_card(payload: BookCardCreate, response: Response, session: SessionDep):
        card, created = await repository.create_or_get(
            session,
            sha256=payload.sha256,
            s3_key=payload.s3_key,
            size_bytes=payload.size_bytes,
            mime_type=payload.mime_type,
            description=payload.description,
            filename=payload.filename,
        )
        await session.commit()
        response.status_code = 201 if created else 200
        return card

    @app.get("/v1/books/{sha256}", response_model=BookCardRead)
    async def get_card(sha256: str, session: SessionDep):
        card = await repository.get(session, sha256)
        if card is None:
            raise HTTPException(status_code=404, detail="Карточка не найдена")
        return card

    @app.get("/v1/books", response_model=list[BookCardRead])
    async def list_cards(
        session: SessionDep,
        limit: Annotated[int, Query(ge=1, le=500)] = 50,
        offset: Annotated[int, Query(ge=0)] = 0,
    ):
        return await repository.list_cards(session, limit=limit, offset=offset)

    @app.patch("/v1/books/{sha256}", response_model=BookCardRead)
    async def update_card(sha256: str, payload: BookCardUpdate, session: SessionDep):
        # Обновляем только переданные поля (exclude_unset), чтобы обновление
        # filename не затирало mime_type и наоборот
        updates = payload.model_dump(exclude_unset=True)
        card = await repository.update_card(session, sha256, updates)
        if card is None:
            raise HTTPException(status_code=404, detail="Карточка не найдена")
        await session.commit()
        return card

    @app.delete("/v1/books/{sha256}", status_code=204)
    async def delete_card(sha256: str, session: SessionDep):
        deleted = await repository.delete(session, sha256)
        if not deleted:
            raise HTTPException(status_code=404, detail="Карточка не найдена")
        await session.commit()

    @app.get("/healthz")
    async def liveness() -> dict:
        return {"status": "alive"}

    @app.get("/readyz")
    async def readiness():
        if not await _check_database(engine):
            raise HTTPException(
                status_code=503, detail={"status": "not_ready", "unavailable": ["postgres"]}
            )
        return {"status": "ready"}

    return app