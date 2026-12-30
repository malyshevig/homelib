"""Резолв названий книг через OpenSearch (индекс book-catalog).

book-search отдаёт чанки с ``sha256``, но без названия. Для ссылок в ответе
(sha256 + название) названия резвятся через индекс book-catalog (``homelib``,
поле ``title``). Это best-effort: если книги нет в индексе или OpenSearch
недоступен — title=None (ссылка по sha256), ответ при этом не ломается.
"""

import asyncio
import logging

logger = logging.getLogger(__name__)


class TitleResolver:
    """Резолв ``sha256 -> title`` через OpenSearch (best-effort)."""

    def __init__(self, client, index: str):
        self._client = client
        self._index = index

    async def resolve(self, sha256s: list[str]) -> dict[str, str | None]:
        """Возвращает карту ``sha256 -> title``; при ошибке или отсутствии — пустую.

        Книги, отсутствующие в индексе, в карту не попадают (вызывающий код
        подставляет для них title=None).
        """
        if not sha256s:
            return {}
        body = {
            "query": {"terms": {"sha256": sha256s}},
            "size": len(sha256s),
            "_source": ["sha256", "title"],
        }
        try:
            result = await asyncio.to_thread(
                self._client.search, index=self._index, body=body
            )
        except Exception:  # noqa: BLE001 — недоступность OpenSearch = названия без имён
            logger.warning("OpenSearch недоступен при резолве названий — title=None")
            return {}
        return {
            hit["_source"]["sha256"]: hit["_source"].get("title")
            for hit in result["hits"]["hits"]
        }
