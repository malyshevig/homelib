"""Точка запуска сервиса book-search.

Порядок старта: настройки → проверка внешних ресурсов (bge-m3, Qdrant) и
наличия коллекции ``homelib`` (её создаёт book-indexer) → запуск uvicorn
(REST и health в одном порту). По SIGTERM/SIGINT uvicorn штатно завершает
обслуживание запросов; в ``finally`` сервис закрывает соединения с Qdrant и
моделью. При недоступности ресурса или отсутствии коллекции запуск завершается
с понятной ошибкой.
"""

import asyncio
import logging

import uvicorn
from qdrant_client import AsyncQdrantClient

from book_search.api import create_app
from book_search.config import Settings
from book_search.embeddings import EmbeddingsClient
from book_search.qdrant_store import QdrantSearchStore

logger = logging.getLogger(__name__)


class StartupError(Exception):
    """Ошибка подготовки к запуску: ресурс недоступен или коллекция не создана."""


def _make_qdrant_client(settings: Settings) -> AsyncQdrantClient:
    """Клиент Qdrant по настройкам сервиса."""
    return AsyncQdrantClient(url=settings.qdrant_url, api_key=settings.qdrant_api_key)


def _make_embeddings_client(settings: Settings) -> EmbeddingsClient:
    """Клиент сервиса модели эмбеддингов по настройкам сервиса."""
    return EmbeddingsClient(
        settings.embeddings_url,
        settings.embeddings_model,
        max_attempts=settings.max_attempts,
    )


async def _close_resources(qdrant_client, embeddings) -> None:
    """Закрывает созданные при старте клиенты при ошибке подготовки."""
    await qdrant_client.close()
    await embeddings.aclose()


async def prepare(settings: Settings):
    """Проверяет внешние ресурсы при старте; при сбое — понятная ошибка.

    Коллекция ``homelib`` создаётся book-indexer; здесь она только проверяется.
    Возвращает (store, embeddings).
    """
    embeddings = _make_embeddings_client(settings)
    qdrant_client = _make_qdrant_client(settings)
    store = QdrantSearchStore(qdrant_client, settings.qdrant_collection)
    try:
        if not await embeddings.check_available():
            raise ConnectionError("сервис не отвечает")
    except Exception as exc:
        await _close_resources(qdrant_client, embeddings)
        raise StartupError(
            f"Сервис модели эмбеддингов недоступен: {settings.embeddings_url}"
        ) from exc
    try:
        if not await store.ping():
            raise ConnectionError("сервер не отвечает")
        if not await store.collection_exists():
            raise LookupError("коллекция отсутствует")
    except LookupError as exc:
        await _close_resources(qdrant_client, embeddings)
        raise StartupError(
            f"Коллекция {settings.qdrant_collection!r} не создана: необходим book-indexer"
        ) from exc
    except Exception as exc:
        await _close_resources(qdrant_client, embeddings)
        raise StartupError(f"Qdrant недоступен: {exc}") from exc
    logger.info("Внешние ресурсы готовы: bge-m3 и Qdrant")
    return store, embeddings


async def run(settings: Settings) -> None:
    """Основной цикл: подготовка ресурсов и запуск REST-сервера."""
    store, embeddings = await prepare(settings)
    app = create_app(store, embeddings)
    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host="0.0.0.0",
            port=settings.port,
            log_level=settings.log_level.lower(),
        )
    )
    try:
        # uvicorn штатно обрабатывает SIGTERM/SIGINT (graceful shutdown)
        await server.serve()
    finally:
        await store.close()
        await embeddings.aclose()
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
