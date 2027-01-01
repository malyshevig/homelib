"""HTTP-клиент сервиса book-cards: s3_key и mime_type оригинала книги.

Нужен для определения формата книги и ключа оригинала в S3 (для рендера
первой страницы), а также даты получения и имени файла. Сетевые сбои и
unexpected-коды приводятся к ``BookCardsError``.
"""

from typing import Any

import httpx

# Базовый таймаут обращения к сервису карточек, секунд
DEFAULT_TIMEOUT = 10.0

# Максимум карточек за один запрос к book-cards (ограничение его API)
_PAGE_SIZE = 500


class BookCardsError(Exception):
    """Ошибка обращения к сервису карточек книг."""


class BookCardsClient:
    """Асинхронный клиент REST API карточек книг."""

    def __init__(self, base_url: str, http_client: httpx.AsyncClient | None = None):
        self._base_url = base_url.rstrip("/")
        self._client = http_client or httpx.AsyncClient(timeout=DEFAULT_TIMEOUT)

    async def get_card(self, sha256: str) -> dict[str, Any] | None:
        """Возвращает карточку по SHA-256 или ``None``, если её нет (404)."""
        response = await self._client.get(f"{self._base_url}/v1/books/{sha256}")
        if response.status_code == 404:
            return None
        if response.status_code != 200:
            raise BookCardsError(f"GET /v1/books/{sha256} вернул код {response.status_code}")
        return response.json()

    async def list_books(self) -> list[dict[str, Any]]:
        """Список всех карточек книг (sha256, s3_key, mime_type, size_bytes, ...).

        book-cards отдаёт не более ``_PAGE_SIZE`` карточек за запрос, поэтому
        список выбирается постранично (offset до пустой страницы) — иначе видна
        лишь первая страница и часть книг теряется.
        """
        books: list[dict[str, Any]] = []
        offset = 0
        while True:
            page = await self._fetch_page(offset)
            books.extend(page)
            if len(page) < _PAGE_SIZE:
                break
            offset += _PAGE_SIZE
        return books

    async def _fetch_page(self, offset: int) -> list[dict[str, Any]]:
        """Одна страница карточек (до ``_PAGE_SIZE``) с указанного offset."""
        response = await self._client.get(
            f"{self._base_url}/v1/books", params={"limit": _PAGE_SIZE, "offset": offset}
        )
        if response.status_code != 200:
            raise BookCardsError(f"GET /v1/books вернул код {response.status_code}")
        return response.json()

    async def aclose(self) -> None:
        """Закрывает underlying HTTP-клиент."""
        await self._client.aclose()
