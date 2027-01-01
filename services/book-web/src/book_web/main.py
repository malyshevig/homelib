"""Точка запуска сервиса book-web.

Порядок старта: настройки → проверка внешних ресурсов (OpenSearch, S3) →
создание приложения (API + health + раздача SPA-статики) → uvicorn. По
SIGTERM/SIGINT uvicorn штатно завершает обслуживание; при недоступности
ресурса запуск завершается понятной ошибкой.

SPA-статика (собранный фронтенд) раздаётся из каталога ``static`` (в образ
она копируется на этапе сборки фронтенда). Если каталога нет (например, в
тестах), раздаётся только API.
"""

import asyncio
import logging
import os

import boto3
import uvicorn
import aio_pika
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from opensearchpy import OpenSearch

from book_web.api import create_app
from book_web.cards_client import BookCardsClient
from book_web.config import Settings
from book_web.db import BookMetadataDB, create_sessionmaker
from book_web.first_page import FirstPageRenderer
from book_web.publisher import BookEventPublisher
from book_web.search import BookSearch
from book_web.semantic_client import SemanticSearchClient
from book_web.storage import MarkdownStorage

logger = logging.getLogger(__name__)

# Каталог собранного фронтенда (в образе — /app/static)
STATIC_DIR = os.environ.get("STATIC_DIR", "static")


class StartupError(Exception):
    """Ошибка подготовки к запуску: внешний ресурс недоступен."""


def _make_opensearch_client(settings: Settings) -> OpenSearch:
    """Клиент OpenSearch по настройкам сервиса."""
    return OpenSearch(
        hosts=[settings.opensearch_url],
        http_auth=(settings.opensearch_user, settings.opensearch_password),
        verify_certs=settings.opensearch_verify_certs,
    )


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


async def prepare(settings: Settings):
    """Проверяет внешние ресурсы при старте; при сбое — понятная ошибка.

    Возвращает (app, cleanup) — готовое приложение и колбэк освобождения
    ресурсов при завершении.
    """
    os_client = _make_opensearch_client(settings)
    search = BookSearch(os_client, settings.opensearch_index)
    if not await search.ping():
        raise StartupError(f"OpenSearch недоступен: {settings.opensearch_url}")

    s3_client = _make_s3_client(settings)
    if not await _check_s3(s3_client, settings.s3_bucket):
        raise StartupError(f"Бакет S3 {settings.s3_bucket!r} недоступен")

    # RabbitMQ — для публикации событий повторной обработки (book.converted/book.ingested)
    try:
        rabbit_connection = await aio_pika.connect_robust(settings.rabbitmq_url)
    except Exception as exc:  # noqa: BLE001 — недоступность брокера = понятная ошибка старта
        raise StartupError(f"RabbitMQ недоступен: {settings.rabbitmq_url}") from exc
    channel = await rabbit_connection.channel()
    publisher = BookEventPublisher(channel)

    metadata_db = BookMetadataDB(create_sessionmaker(settings.book_metadata_database_url))
    cards_client = BookCardsClient(settings.book_cards_url)
    # Семантический поиск (book-search) — вторичная функция: при недоступности
    # сервиса эндпоинт отдаёт 503, запуск book-web от неё не зависит
    semantic_client = SemanticSearchClient(settings.book_search_url)
    first_page = FirstPageRenderer(s3_client, settings.s3_bucket)
    markdown_storage = MarkdownStorage(s3_client, settings.s3_bucket)

    app = create_app(
        search,
        metadata_db,
        cards_client,
        first_page,
        markdown_storage,
        publisher,
        {"opensearch": search.ping, "s3": lambda: _check_s3(s3_client, settings.s3_bucket)},
        semantic_search=semantic_client,
    )
    _add_spa(app)

    async def cleanup() -> None:
        await cards_client.aclose()
        await semantic_client.aclose()
        await channel.close()
        await rabbit_connection.close()
        os_client.close()

    logger.info("Внешние ресурсы готовы: OpenSearch, S3 и RabbitMQ")
    return app, cleanup


def _add_spa(app) -> None:
    """Подключает раздачу SPA-статики, если каталог ``static`` существует."""
    if not os.path.isdir(STATIC_DIR):
        logger.warning("Каталог статики %r не найден — раздаётся только API", STATIC_DIR)
        return
    assets = os.path.join(STATIC_DIR, "assets")
    if os.path.isdir(assets):
        app.mount("/assets", StaticFiles(directory=assets), name="assets")
    index = os.path.join(STATIC_DIR, "index.html")
    if os.path.isfile(index):
        @app.get("/{full_path:path}", include_in_schema=False)
        async def spa(full_path: str):
            # index.html отдаём без кеширования: после передеплоя меняется хеш
            # JS-бандла, и закэшированный старый index.html ссылался бы на
            # несуществующий бандл (пустой экран). JS с хешем в имени кэшируется
            # браузером нормально и подтягивается заново при смене хеша.
            return FileResponse(index, headers={"Cache-Control": "no-cache"})


async def run(settings: Settings) -> None:
    """Основной цикл: подготовка ресурсов и запуск сервера."""
    app, cleanup = await prepare(settings)
    server = uvicorn.Server(
        uvicorn.Config(
            app, host="0.0.0.0", port=settings.port, log_level=settings.log_level.lower()
        )
    )
    logger.info("book-web запущен, ожидание запросов")
    try:
        # uvicorn штатно обрабатывает SIGTERM/SIGINT (graceful shutdown)
        await server.serve()
    finally:
        await cleanup()
    logger.info("Сервис завершён")


def main() -> None:
    """Синхронная точка входа: логирование, настройки, запуск цикла."""
    logging.basicConfig(level=logging.INFO)
    settings = Settings()
    try:
        asyncio.run(run(settings))
    except StartupError as exc:
        logger.critical("Запуск невозможен: %s", exc)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
