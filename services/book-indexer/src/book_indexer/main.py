"""Точка запуска сервиса book-indexer.

Порядок старта: настройки → проверка внешних ресурсов (S3, RabbitMQ, Qdrant,
сервис модели эмбеддингов) и идемпотентное создание коллекции → объявление
топологии и запуск потребления → health-эндпоинты в том же процессе.
По SIGTERM сервис корректно завершается: необработанное сообщение остаётся в
очереди и будет обработано после перезапуска.
"""

import asyncio
import logging
import signal

import aio_pika
import boto3
import uvicorn
from qdrant_client import AsyncQdrantClient

from book_indexer import pipeline
from book_indexer.config import Settings
from book_indexer.embeddings import EmbeddingsClient
from book_indexer.events import ConvertedBookEvent
from book_indexer.health import create_health_app
from book_indexer.qdrant_store import QdrantStore
from book_indexer.rabbitmq import start_consuming
from book_indexer.storage import MarkdownStorage
from book_indexer.tracing import setup_tracing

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


def _make_qdrant_client(settings: Settings) -> AsyncQdrantClient:
    """Клиент Qdrant по настройкам сервиса."""
    return AsyncQdrantClient(
        url=settings.qdrant_url, api_key=settings.qdrant_api_key
    )


def _make_embeddings_client(settings: Settings) -> EmbeddingsClient:
    """Клиент сервиса модели эмбеддингов по настройкам сервиса."""
    return EmbeddingsClient(
        settings.embeddings_url,
        settings.embeddings_model,
        batch_size=settings.embed_batch_size,
        max_attempts=settings.max_attempts,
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
    """Проверяет внешние ресурсы при старте; при сбое — понятная ошибка.

    Дополнительно идемпотентно создаёт коллекцию Qdrant, если её нет.
    Возвращает (connection, s3_client, store, embeddings).
    """
    s3_client = _make_s3_client(settings)
    try:
        await asyncio.to_thread(s3_client.head_bucket, Bucket=settings.s3_bucket)
    except Exception as exc:
        raise StartupError(f"Бакет S3 {settings.s3_bucket!r} недоступен: {exc}") from exc
    try:
        connection = await aio_pika.connect_robust(settings.rabbitmq_url)
    except Exception as exc:
        raise StartupError(f"RabbitMQ недоступен: {exc}") from exc

    qdrant_client = _make_qdrant_client(settings)
    embeddings = _make_embeddings_client(settings)
    store = QdrantStore(qdrant_client, settings.qdrant_collection)
    try:
        if not await store.ping():
            raise ConnectionError("сервер не отвечает")
        await store.ensure_collection()
    except Exception as exc:
        await _close_resources(qdrant_client, embeddings)
        raise StartupError(f"Qdrant недоступен: {exc}") from exc
    try:
        if not await embeddings.check_available():
            raise ConnectionError("сервис не отвечает")
    except Exception as exc:
        await _close_resources(qdrant_client, embeddings)
        raise StartupError(
            f"Сервис модели эмбеддингов недоступен: {settings.embeddings_url}"
        ) from exc

    logger.info("Внешние ресурсы готовы: S3, RabbitMQ, Qdrant, модель")
    return connection, s3_client, store, embeddings


async def _close_resources(qdrant_client, embeddings) -> None:
    """Закрывает созданные при старте клиенты при ошибке подготовки."""
    await qdrant_client.close()
    await embeddings.aclose()


def install_signal_handler(shutdown: asyncio.Event) -> None:
    """Ставит обработчик SIGTERM/SIGINT, выставляющий флаг остановки."""
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, shutdown.set)


async def handle_converted_event(
    body: bytes,
    *,
    storage,
    embeddings,
    store,
    chunk_size: int,
    chunk_overlap: int,
) -> int:
    """Обрабатывает событие book.converted: индексирует книгу в Qdrant."""
    event = ConvertedBookEvent.from_json(body)
    return await pipeline.process_event(
        event,
        storage=storage,
        embeddings=embeddings,
        store=store,
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
    )


async def run(settings: Settings) -> None:
    """Основной цикл: подготовка, потребление сообщений, корректное завершение."""
    shutdown = asyncio.Event()
    install_signal_handler(shutdown)
    connection, s3_client, store, embeddings = await prepare(settings)
    channel = await connection.channel()
    storage = MarkdownStorage(s3_client, settings.s3_bucket)

    async def handler(body: bytes) -> None:
        await handle_converted_event(
            body,
            storage=storage,
            embeddings=embeddings,
            store=store,
            chunk_size=settings.chunk_size,
            chunk_overlap=settings.chunk_overlap,
        )

    health_app = create_health_app(
        {
            "rabbitmq": lambda: _check_rabbitmq(connection),
            "s3": lambda: _check_s3(s3_client, settings.s3_bucket),
            "qdrant": lambda: store.ping(),
            "model": lambda: embeddings.check_available(),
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
        logger.info("book-indexer запущен, ожидание сообщений")
        await shutdown.wait()
    finally:
        health_server.should_exit = True
        await health_task
        await channel.close()
        await connection.close()
        await store.close()
        await embeddings.aclose()
    logger.info("Сервис завершён")


def main() -> None:
    """Синхронная точка входа: логирование, настройки, запуск цикла."""
    logging.basicConfig(level=logging.INFO)
    settings = Settings()
    setup_tracing("book-indexer", settings.tracing_endpoint, settings.tracing_enabled)
    try:
        asyncio.run(run(settings))
    except StartupError as exc:
        logger.critical("Запуск невозможен: %s", exc)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
