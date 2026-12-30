"""Точка запуска сервиса book-catalog.

Порядок старта: настройки → проверка внешних ресурсов (OpenSearch, RabbitMQ) и
идемпотентное создание индекса → объявление топологии и запуск потребления →
REST-сервер (поиск и health) в том же процессе. Потребление колбэковое
(aio-pika), а основным циклом служит ``uvicorn.serve()``: по SIGTERM/SIGINT
uvicorn штатно завершает обслуживание, затем закрываются канал, соединение и
клиент OpenSearch. При недоступности ресурса запуск завершается понятной ошибкой.
"""

import asyncio
import logging

import aio_pika
import uvicorn
from opensearchpy import OpenSearch

from book_catalog import pipeline
from book_catalog.api import create_app
from book_catalog.config import Settings
from book_catalog.events import MetaReadyEvent
from book_catalog.opensearch_store import OpenSearchStore
from book_catalog.rabbitmq import start_consuming
from book_catalog.tracing import setup_tracing

logger = logging.getLogger(__name__)


class StartupError(Exception):
    """Ошибка подготовки к запуску: внешний ресурс недоступен."""


def _make_opensearch_client(settings: Settings) -> OpenSearch:
    """Клиент OpenSearch по настройкам сервиса (HTTPS + авторизация)."""
    return OpenSearch(
        hosts=[settings.opensearch_url],
        http_auth=(settings.opensearch_user, settings.opensearch_password),
        verify_certs=settings.opensearch_verify_certs,
    )


async def _check_rabbitmq(connection) -> bool:
    """RabbitMQ доступен: соединение не закрыто."""
    return not getattr(connection, "is_closed", False)


async def prepare(settings: Settings):
    """Проверяет внешние ресурсы при старте; при сбое — понятная ошибка.

    Дополнительно идемпотентно создаёт индекс OpenSearch, если его нет.
    Возвращает (connection, store).
    """
    client = _make_opensearch_client(settings)
    store = OpenSearchStore(client, settings.opensearch_index)
    try:
        # ping использует indices.exists — операцию, доступную сервисному юзеру
        if not await store.ping():
            raise ConnectionError("сервер не отвечает")
        await store.ensure_index()
    except Exception as exc:
        await store.close()
        raise StartupError(f"OpenSearch недоступен: {exc}") from exc
    try:
        connection = await aio_pika.connect_robust(settings.rabbitmq_url)
    except Exception as exc:
        await store.close()
        raise StartupError(f"RabbitMQ недоступен: {exc}") from exc
    logger.info("Внешние ресурсы готовы: OpenSearch и RabbitMQ")
    return connection, store


async def handle_meta_ready_event(body: bytes, *, store) -> None:
    """Обрабатывает событие book.meta_ready: индексирует книгу в OpenSearch."""
    event = MetaReadyEvent.from_json(body)
    await pipeline.process_event(event, store=store)


async def run(settings: Settings) -> None:
    """Основной цикл: подготовка, потребление, REST-сервер, корректное завершение."""
    connection, store = await prepare(settings)
    channel = await connection.channel()

    async def handler(body: bytes) -> None:
        await handle_meta_ready_event(body, store=store)

    await start_consuming(
        channel, settings.rabbitmq_exchange, handler, settings.max_attempts
    )
    app = create_app(
        store,
        {
            "opensearch": store.ping,
            "rabbitmq": lambda: _check_rabbitmq(connection),
        },
    )
    server = uvicorn.Server(
        uvicorn.Config(
            app, host="0.0.0.0", port=settings.port, log_level=settings.log_level.lower()
        )
    )
    logger.info("book-catalog запущен, ожидание сообщений и запросов")
    try:
        # uvicorn штатно обрабатывает SIGTERM/SIGINT (graceful shutdown)
        await server.serve()
    finally:
        await channel.close()
        await connection.close()
        await store.close()
    logger.info("Сервис завершён")


def main() -> None:
    """Синхронная точка входа: логирование, настройки, запуск цикла."""
    logging.basicConfig(level=logging.INFO)
    settings = Settings()
    setup_tracing("book-catalog", settings.tracing_endpoint, settings.tracing_enabled)
    try:
        asyncio.run(run(settings))
    except StartupError as exc:
        logger.critical("Запуск невозможен: %s", exc)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
