"""S3-хранилище сервиса book-metadata: чтение Markdown-файлов книг.

Сервис только читает Markdown-файлы, записанные сервисом book-converter, по
ключу из события ``book.converted``. Вызовы boto3 (синхронные) обёрнуты в
``asyncio.to_thread``, чтобы не блокировать event loop асинхронного конвейера.
"""

import asyncio
from pathlib import Path


class MarkdownStorage:
    """Скачивание Markdown-файлов книг из S3."""

    def __init__(self, client, bucket: str):
        self._client = client
        self._bucket = bucket

    async def download_markdown(self, s3_key: str, dest: str | Path) -> str:
        """Скачивает Markdown по ключу в файл ``dest`` и возвращает его текст."""
        await asyncio.to_thread(
            self._client.download_file,
            Bucket=self._bucket,
            Key=s3_key,
            Filename=str(dest),
        )
        return Path(dest).read_text(encoding="utf-8")
