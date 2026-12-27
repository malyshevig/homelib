"""Окружение Alembic: метаданные моделей и URL базы из переменной окружения.

Сервис использует асинхронный драйвер asyncpg, поэтому миграции выполняются
через async-движок; секрет в репозиторий не попадает — URL читается из DATABASE_URL.
"""

import asyncio
import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.ext.asyncio import async_engine_from_config

from telegram_book_ingest.models import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _database_url() -> str:
    """URL базы берётся из окружения, чтобы не хранить секрет в репозитории."""
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL не задан в окружении")
    return url


def _configure(connection) -> None:
    """Настраивает контекст миграций и запускает их в транзакции."""
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def _run_async_migrations() -> None:
    """Online-миграции через асинхронное соединение."""
    configuration = config.get_section(config.config_ini_section, {})
    configuration["sqlalchemy.url"] = _database_url()
    connectable = async_engine_from_config(
        configuration, prefix="sqlalchemy.", poolclass=pool.NullPool
    )
    async with connectable.connect() as connection:
        await connection.run_sync(_configure)
    await connectable.dispose()


def _run_offline_migrations() -> None:
    """Offline-режим: генерация SQL без подключения к базе."""
    context.configure(
        url=_database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    _run_offline_migrations()
else:
    asyncio.run(_run_async_migrations())