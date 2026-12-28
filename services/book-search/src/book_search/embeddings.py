"""Получение эмбеддинга запроса через внешний сервис модели (bge-m3).

Сервис модели — OpenAI-совместимый API vLLM: ``POST {EMBEDDINGS_URL}/embeddings``
с телом ``{model, input: [текст]}``. Эмбеддинг запроса должен быть в том же
пространстве векторов, что и проиндексированные чанки (та же модель bge-m3).
При сетевом сбое или ограничении частоты (429) — повторы с экспоненциальным
backoff в пределах ``MAX_ATTEMPTS``.
"""

import asyncio
import logging

import httpx

logger = logging.getLogger(__name__)

# Таймаут запроса к модели
_DEFAULT_TIMEOUT = 60.0


def backoff(attempt: int) -> float:
    """Экспоненциальная задержка между попытками с ограничением сверху."""
    return min(2.0**attempt, 60.0)


class _RateLimitedError(Exception):
    """Ответ модели 429: повторять запрос через backoff."""


class EmbeddingsClient:
    """Клиент сервиса эмбеддингов: один текст на запрос, повторы с backoff."""

    def __init__(
        self,
        url: str,
        model: str,
        *,
        max_attempts: int = 5,
        sleep=asyncio.sleep,
        client: httpx.AsyncClient | None = None,
    ):
        self._base_url = url.rstrip("/")
        self._model = model
        self._max_attempts = max_attempts
        self._sleep = sleep
        # Клиент можно подменить в тестах; иначе создаётся при первом вызове
        self._client = client

    async def embed(self, text: str) -> list[float]:
        """Возвращает эмбеддинг текста с повторами при временных сбоях."""
        last_error: Exception | None = None
        for attempt in range(1, self._max_attempts + 1):
            try:
                return await self._post(text)
            except (httpx.TransportError, _RateLimitedError) as exc:
                last_error = exc
                logger.warning(
                    "Попытка %s/%s получения эмбеддинга не удалась: %s",
                    attempt,
                    self._max_attempts,
                    exc,
                )
                if attempt < self._max_attempts:
                    await self._sleep(backoff(attempt))
        raise last_error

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

    async def _post(self, text: str) -> list[float]:
        """Один запрос к модели; 429 превращается в повторяемую ошибку."""
        client = await self._ensure_client()
        response = await client.post(
            f"{self._base_url}/embeddings",
            json={"model": self._model, "input": [text]},
        )
        if response.status_code == 429:
            raise _RateLimitedError("Модель ответила 429 (ограничение частоты)")
        response.raise_for_status()
        data = response.json()["data"]
        # Эмбеддинги упорядочены по полю index ответа
        return sorted(data, key=lambda item: item["index"])[0]["embedding"]
