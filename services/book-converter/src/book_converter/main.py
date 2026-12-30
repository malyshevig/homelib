"""Точка запуска сервиса book-converter.

Порядок старта: настройки → проверка внешних ресурсов (S3, RabbitMQ) →
объявление топологии и запуск потребления → health-эндпоинты в том же процессе.
По SIGTERM сервис корректно завершается: необработанное сообщение остаётся в
очереди и будет обработано после перезапуска.
"""

import asyncio
import logging
import signal

import aio_pika
import boto3
import uvicorn

from book_converter.config import Settings
from book_converter.events import BookIngestedEvent
from book_converter.health import create_health_app
from book_converter.pipeline import convert_event
from book_converter.rabbitmq import BookEventPublisher, start_consuming
from book_converter.storage import BookStorage
from book_converter.tracing import setup_tracing

logger = logging.getLogger(__name__)


class StartupError(Exception):
    """Ошибка подготовки к запуску: внешний ресурс недоступен."""


def _make_s3_client(settings: Settings):
    """boto3-клиент S3 по настройкам сервиса."""
    return boto3.client(
        "s3",
        endpoint_url=settings.s3_endpoint_url,
        aws_access_key_id=settings.s3_access_key,
        aws_secret_access_key=settings.s3_secret_key,
    )


async def _check_s3(client, bucket: str) -> bool:
    """S3 доступен: бакет существует (boto3 синхронный — выносим в поток)."""
    try:
        await asyncio.to_thread(client.head_bucket, Bucket=bucket)
        return True
    except Exception:  # noqa: BLE001 — недоступность S3 = not ready
        return False


async def _check_rabbitmq(connection) -> bool:
    """RabbitMQ доступен: соединение не закрыто."""
    return not getattr(connection, "is_closed", False)


async def prepare(settings: Settings):
    """Проверяет внешние ресурсы при старте; при сбое — понятная ошибка."""
    s3_client = _make_s3_client(settings)
    try:
        await asyncio.to_thread(s3_client.head_bucket, Bucket=settings.s3_bucket)
    except Exception as exc:
        raise StartupError(f"Бакет S3 {settings.s3_bucket!r} недоступен: {exc}") from exc
    try:
        connection = await aio_pika.connect_robust(settings.rabbitmq_url)
    except Exception as exc:
        raise StartupError(f"RabbitMQ недоступен: {exc}") from exc
    logger.info("Внешние ресурсы готовы: S3 и RabbitMQ")
    return connection, s3_client


def install_signal_handler(shutdown: asyncio.Event) -> None:
    """Ставит обработчик SIGTERM/SIGINT, выставляющий флаг остановки."""
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, shutdown.set)


async def run(settings: Settings) -> None:
    """Основной цикл: подготовка, потребление сообщений, корректное завершение."""
    shutdown = asyncio.Event()
    install_signal_handler(shutdown)
    connection, s3_client = await prepare(settings)
    channel = await connection.channel()
    storage = BookStorage(s3_client, settings.s3_bucket)
    publisher = BookEventPublisher(channel, settings.rabbitmq_exchange)

    async def handler(body: bytes) -> None:
        event = BookIngestedEvent.from_json(body)
        await convert_event(event, storage, publisher)

    health_app = create_health_app(
        {
            "rabbitmq": lambda: _check_rabbitmq(connection),
            "s3": lambda: _check_s3(s3_client, settings.s3_bucket),
        }
    )
    health_server = uvicorn.Server(
        uvicorn.Config(health_app, host="0.0.0.0", port=settings.health_port, log_level="warning")
    )
    health_task = asyncio.create_task(health_server.serve())

    try:
        await start_consuming(channel, settings.rabbitmq_exchange, handler, settings.max_attempts)
        logger.info("book-converter запущен, ожидание сообщений")
        await shutdown.wait()
    finally:
        health_server.should_exit = True
        await health_task
        await channel.close()
        await connection.close()
    logger.info("Сервис завершён")


def main() -> None:
    """Синхронная точка входа: логирование, настройки, запуск цикла."""
    logging.basicConfig(level=logging.INFO)
    settings = Settings()
    setup_tracing("book-converter", settings.tracing_endpoint, settings.tracing_enabled)
    try:
        asyncio.run(run(settings))
    except StartupError as exc:
        logger.critical("Запуск невозможен: %s", exc)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()