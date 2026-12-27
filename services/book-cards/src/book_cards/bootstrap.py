"""Инициализация при старте сервиса book-cards.

Сервис не разворачивает инфраструктуру, но перед приёмом запросов проверяет,
что база данных доступна и миграции применены. При отсутствии применённых
ревизий запуск завершается с указанием выполнить миграции.
"""

import logging

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from book_cards.config import Settings

logger = logging.getLogger(__name__)


class StartupError(Exception):
    """Ошибка подготовки к запуску: база недоступна или миграции не применены."""


async def check_database(settings: Settings) -> None:
    """Проверяет подключение к PostgreSQL простым запросом."""
    engine = create_async_engine(settings.database_url)
    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
    finally:
        await engine.dispose()


async def check_migrations(settings: Settings) -> None:
    """Проверяет, что миграции применены; иначе указывает команду."""
    engine = create_async_engine(settings.database_url)
    applied = False
    try:
        async with engine.connect() as connection:
            try:
                await connection.execute(text("SELECT 1 FROM alembic_version LIMIT 1"))
                applied = True
            except Exception:  # noqa: BLE001 — таблицы нет => миграции не применены
                applied = False
    finally:
        await engine.dispose()
    if not applied:
        raise StartupError("Миграции не применены. Выполните: alembic upgrade head")


async def initialize(settings: Settings) -> None:
    """Готовит базу к работе; при сбое пробрасывает ошибку."""
    await check_database(settings)
    await check_migrations(settings)
    logger.info("База данных карточек книг готова")