"""Хранилище книг в S3-совместимом объектном хранилище (MinIO).

Сервис читает исходные книги и пишет Markdown-файлы. Ключ Markdown детерминированный:
``markdown/<sha256>.md``, что обеспечивает дедупликацию по содержимому книги.
Вызовы boto3 (синхронные) обёрнуты в ``asyncio.to_thread``, чтобы не блокировать
event loop асинхронного конвейера.
"""

import asyncio
from pathlib import Path

from botocore.exceptions import ClientError

# Коды «объект/бакет не найден» для head_object
_NOT_FOUND = {"404", "NoSuchKey", "NoSuchBucket"}


class BookStorage:
    """Чтение исходных книг и запись Markdown в S3."""

    def __init__(self, client, bucket: str):
        self._client = client
        self._bucket = bucket

    @staticmethod
    def markdown_key(sha256: str) -> str:
        """Детерминированный ключ Markdown-объекта ``markdown/<sha256>.md``."""
        return f"markdown/{sha256}.md"

    async def markdown_exists(self, sha256: str) -> bool:
        """Проверяет наличие Markdown-объекта, не поднимая ошибку «не найден»."""
        return await asyncio.to_thread(self._head, self.markdown_key(sha256))

    def _head(self, key: str) -> bool:
        try:
            self._client.head_object(Bucket=self._bucket, Key=key)
            return True
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code")
            if code in _NOT_FOUND:
                return False
            raise

    async def download_book(self, s3_key: str, dest: str | Path) -> None:
        """Скачивает исходную книгу по ключу в локальный файл ``dest``."""
        await asyncio.to_thread(
            self._client.download_file,
            Bucket=self._bucket,
            Key=s3_key,
            Filename=str(dest),
        )

    async def upload_markdown(self, sha256: str, markdown_text: str) -> str:
        """Загружает Markdown-файл и возвращает его ключ в хранилище."""
        key = self.markdown_key(sha256)
        await asyncio.to_thread(
            self._client.put_object,
            Bucket=self._bucket,
            Key=key,
            Body=markdown_text.encode("utf-8"),
        )
        return key