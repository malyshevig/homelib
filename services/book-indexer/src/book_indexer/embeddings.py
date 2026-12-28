"""Получение эмбеддингов через внешний сервис модели (bge-m3).

Сервис модели — OpenAI-совместимый API vLLM: ``POST {EMBEDDINGS_URL}/embeddings``
с телом ``{model, input: [тексты чанков]}``. Чанки отправляются батчами
(``EMBED_BATCH_SIZE``); при сетевом сбое или ограничении частоты (429) —
повторы с экспоненциальным backoff в пределах ``MAX_ATTEMPTS``.
"""

import asyncio
import logging

import httpx

logger = logging.getLogger(__name__)

# Таймаут запроса к модели: эмбеддинги батча могут считаться долго
_DEFAULT_TIMEOUT = 60.0


def backoff(attempt: int) -> float:
    """Экспоненциальная задержка между попытками с ограничением сверху."""
    return min(2.0**attempt, 60.0)


class _RateLimitedError(Exception):
    """Ответ модели 429: повторять запрос через backoff."""


class EmbeddingsClient:
    """Клиент сервиса эмбеддингов: батчи, повторы с backoff, проверка доступности."""

    def __init__(
        self,
        url: str,
        model: str,
        *,
        batch_size: int = 32,
        max_attempts: int = 5,
        sleep=asyncio.sleep,
        client: httpx.AsyncClient | None = None,
    ):
        self._base_url = url.rstrip("/")
        self._model = model
        self._batch_size = batch_size
        self._max_attempts = max_attempts
        self._sleep = sleep
        # Клиент можно подменить в тестах; иначе создаётся при первом вызове
        self._client = client

    async def embed(self, texts: list[str]) -> list[list[float]]:
        """Возвращает эмбеддинги для всех текстов, сохраняя их порядок."""
        vectors: list[list[float]] = []
        for start in range(0, len(texts), self._batch_size):
            batch = texts[start : start + self._batch_size]
            vectors.extend(await self._embed_batch(batch))
        return vectors

    async def check_available(self) -> bool:
        """Сервис модели доступен: отвечает на ``GET {EMBEDDINGS_URL}/models``."""
        try:
            client = await self._ensure_client()
            response = await client.get(f"{self._base_url}/models")
            return response.status_code == 200
        except Exception:  # noqa: BLE001 — недоступность модели = not ready
            return False

    async def aclose(self) -> None:
        """Закрывает httpx-клиент, если он создан самим клиентом."""
        if self._client is not None:
            await self._client.aclose()

    async def _ensure_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=_DEFAULT_TIMEOUT)
        return self._client

    async def _embed_batch(self, texts: list[str]) -> list[list[float]]:
        """Один батч с повторами при сетевом сбое или 429."""
        last_error: Exception | None = None
        for attempt in range(1, self._max_attempts + 1):
            try:
                return await self._post_batch(texts)
            except (httpx.TransportError, _RateLimitedError) as exc:
                last_error = exc
                logger.warning(
                    "Попытка %s/%s получения эмбеддингов не удалась: %s",
                    attempt,
                    self._max_attempts,
                    exc,
                )
                if attempt < self._max_attempts:
                    await self._sleep(backoff(attempt))
        raise last_error

    async def _post_batch(self, texts: list[str]) -> list[list[float]]:
        """Один запрос к модели; 429 превращается в повторяемую ошибку."""
        client = await self._ensure_client()
        response = await client.post(
            f"{self._base_url}/embeddings",
            json={"model": self._model, "input": texts},
        )
        if response.status_code == 429:
            raise _RateLimitedError("Модель ответила 429 (ограничение частоты)")
        response.raise_for_status()
        data = response.json()["data"]
        # Порядок эмбеддингов восстанавливаем по полю index ответа
        return [item["embedding"] for item in sorted(data, key=lambda item: item["index"])]
