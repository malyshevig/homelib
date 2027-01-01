"""HTTP-клиент локального REST-сервиса метаданных по ISBN.

Сервис «ISBN Book Lookup Service» (``GET /api/v1/books/{isbn}``) сам пробует
isbnlib, а при отсутствии результата подключает LLM-агент с веб-поиском —
поэтому цепочка сервисов (openl → wiki → goob) больше не нужна: book-metadata
делает один запрос и получает либо метаданные, либо «не найдено».

Ответы сервиса:
- ``200`` — ``BookInfo`` (метаданные + ``source``: ``isbnlib`` или ``llm``);
- ``400``/``404`` — ISBN некорректен или книга не найдена (пропуск без повторов);
- сетевая ошибка, ``429``, ``5xx`` — временный сбой (повтор с backoff).

Клиент согласован с :class:`~book_metadata.cards_client.BookCardsClient`
(``httpx.AsyncClient``, инъекция клиента и задержки для тестов).
"""

import asyncio
from typing import Any

import httpx

from book_metadata.isbn import backoff

# Базовый таймаут обращения к REST-сервису, секунд. Щедрый: LLM-fallback
# (веб-поиск + генерация) может занимать десятки секунд.
DEFAULT_TIMEOUT = 120.0


class MetadataServiceError(Exception):
    """REST-сервис метаданных ответил временной ошибкой после всех попыток."""


class MetadataClient:
    """Асинхронный клиент REST-сервиса метаданных по ISBN."""

    def __init__(
        self,
        base_url: str,
        *,
        timeout: float = DEFAULT_TIMEOUT,
        http_client: httpx.AsyncClient | None = None,
    ):
        self._base_url = base_url.rstrip("/")
        self._client = http_client or httpx.AsyncClient(timeout=timeout)

    async def fetch_metadata(
        self,
        isbn: str,
        *,
        max_attempts: int = 5,
        sleep=asyncio.sleep,
    ) -> tuple[dict, str] | None:
        """Возвращает ``(метаданные, source)`` или ``None``, если не найдены.

        ``метаданные`` — словарь с полями ``title``, ``authors``, ``publisher``,
        ``year``, ``description``, ``cover_url`` (чистые ключи ответа REST);
        ``source`` — источник из ответа (``isbnlib`` или ``llm``).

        ``400``/``404`` — ``None`` без повторов (ISBN не найден/некорректен).
        Сетевой сбой, ``429``, ``5xx`` — повтор с экспоненциальным backoff в
        пределах ``max_attempts``, затем проброс последней ошибки (слой RabbitMQ
        решает, отправлять ли сообщение в DLQ).
        """
        last_error: Exception | None = None
        for attempt in range(1, max_attempts + 1):
            try:
                response = await self._client.get(
                    f"{self._base_url}/api/v1/books/{isbn}"
                )
            except Exception as exc:  # noqa: BLE001 — сетевой сбой = повод для повтора
                last_error = exc
            else:
                if response.status_code == 200:
                    data: dict[str, Any] = response.json()
                    return self._to_meta(data), data.get("source")
                if response.status_code in (400, 404):
                    return None  # ISBN не найден/некорректен: пропуск без повторов
                # Прочие коды (429, 5xx, unexpected) — временный сбой
                last_error = MetadataServiceError(
                    f"REST-сервис метаданных ответил {response.status_code}"
                )
            if attempt >= max_attempts:
                break
            await sleep(backoff(attempt))
        raise last_error if last_error else MetadataServiceError(
            "REST-сервис метаданных не ответил"
        )

    @staticmethod
    def _to_meta(data: dict[str, Any]) -> dict:
        """Выделяет из ответа REST поля, нужные конвейеру (чистые ключи)."""
        return {
            "title": data.get("title"),
            "authors": data.get("authors"),
            "publisher": data.get("publisher"),
            "year": data.get("year"),
            "description": data.get("description"),
            "cover_url": data.get("cover_url"),
        }

    async def aclose(self) -> None:
        """Закрывает underlying HTTP-клиент."""
        await self._client.aclose()