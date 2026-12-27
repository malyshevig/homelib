"""Точка запуска сервиса book-cards.

Порядок старта: настройки → проверка базы и миграций → запуск HTTP-сервера
FastAPI с REST API карточек и health-эндпоинтами.
"""

import asyncio
import logging

import uvicorn

from book_cards.app import create_app
from book_cards.bootstrap import StartupError, initialize
from book_cards.config import Settings

logger = logging.getLogger(__name__)


def main() -> None:
    """Синхронная точка входа: логирование, настройки, проверка БД, запуск."""
    logging.basicConfig(level=logging.INFO)
    settings = Settings()
    try:
        asyncio.run(initialize(settings))
    except StartupError as exc:
        logger.critical("Запуск невозможен: %s", exc)
        raise SystemExit(1) from exc
    app = create_app(settings)
    uvicorn.run(app, host="0.0.0.0", port=settings.port, log_level=settings.log_level.lower())


if __name__ == "__main__":
    main()