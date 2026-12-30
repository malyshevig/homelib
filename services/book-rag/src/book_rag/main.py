"""Точка запуска сервиса book-rag.

Порядок старта: настройки → сборка RAG-агента (ретривер book-search, модель
Qwen, резолв названий через OpenSearch) → проверка доступности book-search и
модели → uvicorn (вопрос-ответ + health). OpenSearch при старте не проверяется:
названия книг — best-effort (при недоступности ссылка по sha256). По SIGTERM/
SIGINT uvicorn штатно завершает обслуживание; при недоступности ресурса запуск
завершается понятной ошибкой.
"""

import asyncio
import logging
import os

import httpx
import uvicorn
from opensearchpy import OpenSearch

from book_rag.api import create_app
from book_rag.config import Settings
from book_rag.rag import RagAgent, build_chain, build_llm
from book_rag.retriever import BookSearchRetriever
from book_rag.titles import TitleResolver

logger = logging.getLogger(__name__)


class StartupError(Exception):
    """Ошибка подготовки к запуску: внешний ресурс недоступен."""


def _build_langfuse_callbacks(settings: Settings) -> list:
    """Создаёт Langfuse CallbackHandler при заданных ключах; best-effort.

    Langfuse читает конфигурацию из переменных окружения, поэтому host и ключи
    выставляются в окружение из настроек. Без ключей трассировка выключена
    (пустой список); ошибка создания обработчика сервис не ломает.
    """
    if not settings.langfuse_public_key or not settings.langfuse_secret_key:
        return []
    os.environ["LANGFUSE_HOST"] = settings.langfuse_host
    os.environ["LANGFUSE_PUBLIC_KEY"] = settings.langfuse_public_key
    os.environ["LANGFUSE_SECRET_KEY"] = settings.langfuse_secret_key
    try:
        from langfuse.langchain import CallbackHandler

        return [CallbackHandler()]
    except Exception:  # noqa: BLE001 — ошибка трассировки не должна ломать сервис
        logger.warning("Не удалось создать Langfuse-обработчик — трассировка выключена")
        return []


async def prepare(settings: Settings):
    """Собирает RAG-агента и проверяет book-search и модель при старте.

    Возвращает ``(agent, checks, cleanup)``: ``checks`` — проверки для
    readiness, ``cleanup`` — освобождение ресурсов при завершении.
    """
    os_client = OpenSearch(
        hosts=[settings.opensearch_url],
        http_auth=(settings.opensearch_user, settings.opensearch_password),
        verify_certs=False,
    )
    title_resolver = TitleResolver(os_client, settings.opensearch_index)
    retriever = BookSearchRetriever(
        book_search_url=settings.book_search_url, top_k=settings.top_k
    )
    callbacks = _build_langfuse_callbacks(settings)
    agent = RagAgent(
        retriever, build_chain(build_llm(settings)), title_resolver, callbacks=callbacks
    )
    check_client = httpx.AsyncClient(timeout=5.0)

    async def check_book_search() -> bool:
        try:
            response = await check_client.get(f"{settings.book_search_url}/healthz")
            return response.status_code == 200
        except Exception:  # noqa: BLE001 — недоступность book-search = not ready
            return False

    async def check_model() -> bool:
        try:
            response = await check_client.get(f"{settings.llm_url}/models")
            return response.status_code == 200
        except Exception:  # noqa: BLE001 — недоступность модели = not ready
            return False

    async def cleanup() -> None:
        retriever.close()
        os_client.close()
        await check_client.aclose()

    if not await check_book_search():
        await cleanup()
        raise StartupError(f"book-search недоступен: {settings.book_search_url}")
    if not await check_model():
        await cleanup()
        raise StartupError(f"модель Qwen недоступна: {settings.llm_url}")

    logger.info("Внешние ресурсы готовы: book-search и модель Qwen")
    return agent, {"book_search": check_book_search, "model": check_model}, cleanup


async def run(settings: Settings) -> None:
    """Основной цикл: подготовка агента и запуск сервера."""
    agent, checks, cleanup = await prepare(settings)
    app = create_app(agent, checks)
    server = uvicorn.Server(
        uvicorn.Config(
            app, host="0.0.0.0", port=settings.port, log_level=settings.log_level.lower()
        )
    )
    logger.info("book-rag запущен, ожидание запросов")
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
