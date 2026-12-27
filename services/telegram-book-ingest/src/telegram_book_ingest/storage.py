"""Хранилище книг в S3-совместимом объектном хранилище (MinIO).

Книга потоково записывается во временный файл с лимитом ``MAX_FILE_SIZE_MB``,
по содержимому считается SHA-256, ключ объекта детерминированный:
``books/<sha256><ext>``. Если объект с таким ключом уже есть, загрузка
переиспользуется. Временный файл удаляется в любом случае.
"""

import hashlib
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from botocore.exceptions import ClientError

# Коды «объект/бакет не найден» для head_object
_NOT_FOUND = {"404", "NoSuchKey", "NoSuchBucket"}


class FileTooLarge(Exception):
    """Файл превышает настроенный лимит MAX_FILE_SIZE_MB."""


@dataclass(frozen=True)
class StoredBook:
    """Результат сохранения книги в хранилище."""

    sha256: str
    s3_key: str
    size_bytes: int


def object_key(sha256: str, filename: str) -> str:
    """Детерминированный ключ ``books/<sha256><ext>``."""
    return f"books/{sha256}{Path(filename).suffix.lower()}"


async def _aiter_chunks(chunks):
    """Итерирует синхронную или асинхронную последовательность байтов."""
    if hasattr(chunks, "__aiter__"):
        async for chunk in chunks:
            yield chunk
    else:
        for chunk in chunks:
            yield chunk


class BookStorage:
    """Загрузка книг в S3 с дедупликацией по содержимому."""

    def __init__(self, client, bucket: str, max_size_mb: int):
        self._client = client
        self._bucket = bucket
        self._max_bytes = max_size_mb * 1024 * 1024

    async def store(self, chunks, filename: str) -> StoredBook:
        """Потоково пишет книгу во временный файл и грузит в S3.

        ``chunks`` — синхронная или асинхронная последовательность байтов.
        Превышение лимита прерывает загрузку; временный файл удаляется всегда.
        Уже существующий объект не перезагружается.
        """
        descriptor, path = tempfile.mkstemp(suffix=".bin")
        os.close(descriptor)
        size = 0
        digest = hashlib.sha256()
        try:
            with open(path, "wb") as target:
                async for chunk in _aiter_chunks(chunks):
                    size += len(chunk)
                    if size > self._max_bytes:
                        raise FileTooLarge(f"Файл больше {self._max_bytes} байт")
                    digest.update(chunk)
                    target.write(chunk)
            sha256 = digest.hexdigest()
            key = object_key(sha256, filename)
            if not self._exists(key):
                self._client.upload_file(path, self._bucket, key)
            return StoredBook(sha256=sha256, s3_key=key, size_bytes=size)
        finally:
            os.unlink(path)

    def _exists(self, key: str) -> bool:
        """Проверяет наличие объекта, не поднимая ошибку для «не найден»."""
        try:
            self._client.head_object(Bucket=self._bucket, Key=key)
            return True
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code")
            if code in _NOT_FOUND:
                return False
            raise