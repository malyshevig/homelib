"""HTTP-клиент сервиса карточек книг (book-cards REST API).

``telegram-book-ingest`` сохраняет карточки книг не напрямую в базу, а через
REST API сервиса ``book-cards``. Клиент инкапсулирует обращения к ``/v1/books``
и приводит сетевые сбои и unexpected-коды к единому ``BookCardsError``, чтобы
конвейер мог не сдвигать курсор при недоступности сервиса карточек.
"""

from typing import Any

import httpx

# Базовый таймаут обращения к сервису карточек, секунд
DEFAULT_TIMEOUT = 10.0


class BookCardsError(Exception):
    """Ошибка обращения к сервису карточек книг (сеть или unexpected код)."""


class BookCardsClient:
    """Асинхронный клиент REST API карточек книг."""

    def __init__(self, base_url: str, http_client: httpx.AsyncClient | None = None):
        self._base_url = base_url.rstrip("/")
        # Собственный клиент с таймаутом; для тестов подменяется снаружи
        self._client = http_client or httpx.AsyncClient(timeout=DEFAULT_TIMEOUT)

    async def get_card(self, sha256: str) -> dict[str, Any] | None:
        """Возвращает карточку по SHA-256 или ``None``, если её нет (404)."""
        response = await self._send(
            lambda: self._client.get(f"{self._base_url}/v1/books/{sha256}")
        )
        if response.status_code == 404:
            return None
        self._ensure_ok(response, f"GET /v1/books/{sha256}")
        return response.json()

    async def create_card(
        self,
        *,
        sha256: str,
        s3_key: str,
        size_bytes: int,
        mime_type: str | None,
        description: str | None = None,
        filename: str | None = None,
    ) -> dict[str, Any]:
        """Создаёт карточку книги; повтор того же SHA-256 идемпотентен.

        ``description`` — описание книги (например, текст сообщения Telegram);
        ``filename`` — имя исходного файла; опционально, задаётся при создании.
        """
        payload = {
            "sha256": sha256,
            "s3_key": s3_key,
            "size_bytes": size_bytes,
            "mime_type": mime_type,
            "description": description,
            "filename": filename,
        }
        response = await self._send(lambda: self._client.post(f"{self._base_url}/v1/books", json=payload))
        self._ensure_ok(response, "POST /v1/books", allowed=(200, 201))
        return response.json()

    async def _send(self, request):
        """Выполняет запрос, приводя сетевые сбои к BookCardsError."""
        try:
            return await request()
        except httpx.HTTPError as exc:  # noqa: BLE001 — любая сетевая ошибка = недоступность
            raise BookCardsError(f"Сервис карточек недоступен: {exc}") from exc

    @staticmethod
    def _ensure_ok(response, action: str, allowed: tuple[int, ...] = (200,)) -> None:
        """Проверяет код ответа; unexpected код приводит к BookCardsError."""
        if response.status_code not in allowed:
            raise BookCardsError(f"{action} вернул код {response.status_code}")

    async def aclose(self) -> None:
        """Закрывает underlying HTTP-клиент."""
        await self._client.aclose()