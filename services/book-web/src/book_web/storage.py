"""Проверка наличия markdown книги в S3 для решения о повторной обработке.

Книга конвертируется в markdown по ключу ``markdown/<sha256>.md``. Наличие этого
объекта определяет, какое событие публиковать при повторной обработке: если
markdown есть — достаточно повторить обогащение метаданными (``book.converted``),
если нет — сначала конвертация (``book.ingested``).
"""

import asyncio
import logging

logger = logging.getLogger(__name__)


class MarkdownStorage:
    """Проверка существования markdown книги в S3."""

    def __init__(self, s3_client, bucket: str):
        self._s3 = s3_client
        self._bucket = bucket

    async def markdown_exists(self, sha256: str) -> bool:
        """Существует ли ``markdown/<sha256>.md`` в S3.

        Отсутствие объекта или ошибка S3 дают ``False`` — для повторной
        обработки это означает «сначала конвертация» (безопасный fallback:
        конвертер идемпотентен по sha256).
        """
        key = f"markdown/{sha256}.md"
        try:
            await asyncio.to_thread(self._s3.head_object, Bucket=self._bucket, Key=key)
            return True
        except Exception:  # noqa: BLE001 — нет объекта или сбой S3 = markdown нет
            return False

    def get_object_body(self, s3_key: str):
        """Возвращает тело S3-объекта (StreamingBody) для стриминга оригинала.

        Синхронный вызов (boto3) — вызывается через ``asyncio.to_thread``.
        Бросает исключение, если объект не найден или S3 недоступен.
        """
        return self._s3.get_object(Bucket=self._bucket, Key=s3_key)["Body"]