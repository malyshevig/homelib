"""Точка запуска сервиса book-metadata.

Порядок старта: настройки → проверка внешних ресурсов (S3, RabbitMQ,
PostgreSQL) и применённых миграций → объявление топологии и запуск потребления
→ health-эндпоинты в том же процессе. По SIGTERM сервис корректно завершается:
необработанное сообщение остаётся в очереди и будет обработано после перезапуска.
"""

import asyncio
import logging
import signal

import aio_pika
import boto3
import uvicorn
from sqlalchemy import inspect, text

from book_metadata import db, pipeline
from book_metadata.cards_client import BookCardsClient
from book_metadata.config import Settings
from book_metadata.events import BookMetaReadyEvent, ConvertedBookEvent
from book_metadata.health import create_health_app
from book_metadata.metadata_client import MetadataClient
from book_metadata.models import BookMetadata
from book_metadata.rabbitmq import MetaReadyPublisher, start_consuming
from book_metadata.storage import MarkdownStorage
from book_metadata.tracing import setup_tracing

logger = logging.getLogger(__name__)


class StartupError(Exception):
    """Ошибка подготовки к запуску: ресурс недоступен или миграции не применены."""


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


async def _check_database(engine) -> bool:
    """PostgreSQL доступен: соединение устанавливается и запрос проходит."""
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return True
    except Exception:  # noqa: BLE001 — недоступность БД = not ready
        return False


async def prepare(settings: Settings):
    """Проверяет внешние ресурсы и миграции при старте; при сбое — понятная ошибка."""
    s3_client = _make_s3_client(settings)
    try:
        await asyncio.to_thread(s3_client.head_bucket, Bucket=settings.s3_bucket)
    except Exception as exc:
        raise StartupError(f"Бакет S3 {settings.s3_bucket!r} недоступен: {exc}") from exc
    try:
        connection = await aio_pika.connect_robust(settings.rabbitmq_url)
    except Exception as exc:
        raise StartupError(f"RabbitMQ недоступен: {exc}") from exc
    engine = db.create_engine(settings.database_url)
    try:
        async with engine.connect() as conn:
            tables = await conn.run_sync(
                lambda sync_conn: inspect(sync_conn).get_table_names()
            )
    except Exception as exc:
        await engine.dispose()
        raise StartupError(f"PostgreSQL недоступен: {exc}") from exc
    if "book_metadata" not in tables:
        await engine.dispose()
        raise StartupError("Миграции не применены: выполните `alembic upgrade head`")
    logger.info("Внешние ресурсы готовы: S3, RabbitMQ, PostgreSQL")
    return connection, s3_client, engine


def install_signal_handler(shutdown: asyncio.Event) -> None:
    """Ставит обработчик SIGTERM/SIGINT, выставляющий флаг остановки."""
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, shutdown.set)


def _to_meta_ready_event(
    metadata: BookMetadata, event: ConvertedBookEvent
) -> BookMetaReadyEvent:
    """Собирает событие book.meta_ready из записи метаданных и исходного события.

    ``filename`` и ``description`` (caption сообщения Telegram) берутся из
    события — в записи метаданных их нет, но они нужны для каталожного поиска.
    """
    return BookMetaReadyEvent(
        sha256=metadata.sha256,
        isbn=metadata.isbn,
        markdown_s3_key=metadata.markdown_key,
        title=metadata.title,
        authors=metadata.authors,
        publisher=metadata.publisher,
        year=metadata.year,
        source=metadata.source,
        enriched_at=metadata.fetched_at,
        filename=event.filename,
        description=event.caption,
    )


async def handle_converted_event(
    body: bytes,
    *,
    sessionmaker,
    storage,
    publisher,
    cards_client=None,
    metadata_client,
    max_attempts: int,
):
    """Обрабатывает событие book.converted: обогащение, commit, публикация.

    Возвращает сохранённые BookMetadata или None при пропуске. Событие
    публикуется только после commit транзакции метаданных, поэтому потребитель
    всегда может прочитать запись из БД.
    """
    event = ConvertedBookEvent.from_json(body)
    async with sessionmaker() as session:
        metadata = await pipeline.process_event(
            event,
            session=session,
            storage=storage,
            cards_client=cards_client,
            metadata_client=metadata_client,
            max_attempts=max_attempts,
        )
        await session.commit()
    if metadata is not None:
        await publisher.publish_meta_ready(_to_meta_ready_event(metadata, event))
    return metadata


async def run(settings: Settings) -> None:
    """Основной цикл: подготовка, потребление сообщений, корректное завершение."""
    shutdown = asyncio.Event()
    install_signal_handler(shutdown)
    connection, s3_client, engine = await prepare(settings)
    channel = await connection.channel()
    sessionmaker = db.create_sessionmaker(engine)
    storage = MarkdownStorage(s3_client, settings.s3_bucket)
    publisher = MetaReadyPublisher(channel, settings.rabbitmq_exchange)
    cards_client = BookCardsClient(settings.book_cards_url)
    metadata_client = MetadataClient(
        settings.metadata_service_url, timeout=settings.metadata_service_timeout
    )

    async def handler(body: bytes) -> None:
        await handle_converted_event(
            body,
            sessionmaker=sessionmaker,
            storage=storage,
            publisher=publisher,
            cards_client=cards_client,
            metadata_client=metadata_client,
            max_attempts=settings.max_attempts,
        )

    health_app = create_health_app(
        {
            "rabbitmq": lambda: _check_rabbitmq(connection),
            "s3": lambda: _check_s3(s3_client, settings.s3_bucket),
            "database": lambda: _check_database(engine),
        }
    )
    health_server = uvicorn.Server(
        uvicorn.Config(
            health_app, host="0.0.0.0", port=settings.health_port, log_level="warning"
        )
    )
    health_task = asyncio.create_task(health_server.serve())

    try:
        await start_consuming(
            channel, settings.rabbitmq_exchange, handler, settings.max_attempts
        )
        logger.info("book-metadata запущен, ожидание сообщений")
        await shutdown.wait()
    finally:
        health_server.should_exit = True
        await health_task
        await channel.close()
        await connection.close()
        await engine.dispose()
        await cards_client.aclose()
        await metadata_client.aclose()
    logger.info("Сервис завершён")


def main() -> None:
    """Синхронная точка входа: логирование, настройки, запуск цикла."""
    logging.basicConfig(level=logging.INFO)
    settings = Settings()
    setup_tracing("book-metadata", settings.tracing_endpoint, settings.tracing_enabled)
    try:
        asyncio.run(run(settings))
    except StartupError as exc:
        logger.critical("Запуск невозможен: %s", exc)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
