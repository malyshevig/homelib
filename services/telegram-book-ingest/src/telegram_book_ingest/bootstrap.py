"""Инициализация внешних ресурсов при старте сервиса.

Сервис не разворачивает инфраструктуру, но при старте идемпотентно готовит
то, что без него не работает: проверяет подключение к PostgreSQL, создаёт
бакет S3 при отсутствии и объявляет durable exchange в RabbitMQ.
"""

import logging

import aio_pika
import boto3
from botocore.exceptions import ClientError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from telegram_book_ingest.config import Settings

logger = logging.getLogger(__name__)


async def check_database(settings: Settings) -> None:
    """Проверяет подключение к PostgreSQL простым запросом."""
    engine = create_async_engine(settings.database_url)
    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
    finally:
        await engine.dispose()


def ensure_bucket(settings: Settings) -> None:
    """Идемпотентно создаёт бакет S3, если его ещё нет."""
    client = boto3.client(
        "s3",
        endpoint_url=settings.s3_endpoint_url,
        aws_access_key_id=settings.s3_access_key,
        aws_secret_access_key=settings.s3_secret_key,
    )
    try:
        client.head_bucket(Bucket=settings.s3_bucket)
        logger.info("Бакет %s уже существует", settings.s3_bucket)
        return
    except ClientError:
        pass
    client.create_bucket(Bucket=settings.s3_bucket)
    logger.info("Бакет %s создан", settings.s3_bucket)


async def ensure_exchange(settings: Settings) -> None:
    """Объявляет durable topic exchange в RabbitMQ."""
    connection = await aio_pika.connect_robust(settings.rabbitmq_url)
    try:
        channel = await connection.channel()
        await channel.declare_exchange(
            settings.rabbitmq_exchange,
            aio_pika.ExchangeType.TOPIC,
            durable=True,
        )
        logger.info("Exchange %s объявлен", settings.rabbitmq_exchange)
    finally:
        await connection.close()


async def initialize(settings: Settings) -> None:
    """Готовит все внешние ресурсы к работе; при сбое пробрасывает ошибку."""
    await check_database(settings)
    ensure_bucket(settings)
    await ensure_exchange(settings)