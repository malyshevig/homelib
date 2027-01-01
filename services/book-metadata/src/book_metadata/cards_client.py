"""HTTP-клиент сервиса book-cards: описание книги (caption) для карточки без библиографии.

Нужен как fallback-источник названия: когда в событии ``book.converted`` нет
ни ``caption``, ни ``filename`` (например, событие от старого конвертера),
название карточки берётся из ``description`` карточки book-cards — там хранится
caption сообщения Telegram, переданный при импорте.

Клиент best-effort: при недоступности book-cards или ошибке ``get_description``
возвращает ``None`` — создание карточки без библиографии не должно падать.
"""

from typing import Any

import httpx

# Базовый таймаут обращения к сервису карточек, секунд
DEFAULT_TIMEOUT = 10.0


class BookCardsClient:
    """Асинхронный клиент REST API карточек книг (только чтение описания)."""

    def __init__(self, base_url: str, http_client: httpx.AsyncClient | None = None):
        self._base_url = base_url.rstrip("/")
        self._client = http_client or httpx.AsyncClient(timeout=DEFAULT_TIMEOUT)

    async def get_description(self, sha256: str) -> str | None:
        """Возвращает ``description`` карточки по SHA-256 или ``None``.

        ``None`` возвращается при 404, unexpected-кодах и сетевых сбоях —
        вызывающий трактует это как «название недоступно» и не падает.
        """
        try:
            response = await self._client.get(f"{self._base_url}/v1/books/{sha256}")
        except Exception:  # noqa: BLE001 — book-cards недоступен = названия нет
            return None
        if response.status_code != 200:
            return None
        data: dict[str, Any] = response.json()
        return data.get("description")

    async def aclose(self) -> None:
        """Закрывает underlying HTTP-клиент."""
        await self._client.aclose()