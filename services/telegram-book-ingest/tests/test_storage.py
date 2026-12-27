"""Тесты S3-хранилища с моком: загрузка, дедупликация, лимит, очистка."""

import os
import tempfile

import pytest
from botocore.exceptions import ClientError

from telegram_book_ingest import storage


class _FakeS3:
    """Моку-независимый фейк S3: хранит объекты и считает загрузки."""

    def __init__(self):
        self.objects: dict[str, bytes] = {}
        self.uploaded: list[str] = []

    def head_object(self, Bucket, Key):
        if Key not in self.objects:
            raise ClientError({"Error": {"Code": "404", "Message": "NoSuchKey"}}, "HeadObject")
        return {}

    def upload_file(self, path, bucket, key):
        with open(path, "rb") as handle:
            self.objects[key] = handle.read()
        self.uploaded.append(key)


def test_object_key_uses_sha_and_lower_ext() -> None:
    """Ключ детерминированный: books/<sha256><ext> в нижнем регистре."""
    assert storage.object_key("abc123", "Book.EPUB") == "books/abc123.epub"


@pytest.mark.asyncio
async def test_store_uploads_new_object() -> None:
    """Новый объект грузится в S3, результат несёт sha256, ключ и размер."""
    client = _FakeS3()

    result = await storage.BookStorage(client, "books", 10).store([b"content"], "book.epub")

    assert result.size_bytes == len(b"content")
    assert result.s3_key == f"books/{result.sha256}.epub"
    assert client.uploaded == [result.s3_key]


@pytest.mark.asyncio
async def test_store_reuses_key_for_same_sha_different_name() -> None:
    """Тот же SHA-256 с другим именем переиспользует ключ, без второй загрузки."""
    book = storage.BookStorage(_FakeS3(), "books", 10)
    client = book._client

    first = await book.store([b"content"], "book1.epub")
    second = await book.store([b"content"], "book2.epub")

    assert first.sha256 == second.sha256
    assert first.s3_key == second.s3_key
    assert client.uploaded == [first.s3_key]


@pytest.mark.asyncio
async def test_store_rejects_oversized_file() -> None:
    """Файл больше MAX_FILE_SIZE_MB отклоняется до загрузки в S3."""
    client = _FakeS3()

    with pytest.raises(storage.FileTooLarge):
        await storage.BookStorage(client, "books", 1).store([b"x" * (2 * 1024 * 1024)], "big.epub")

    assert client.uploaded == []


@pytest.mark.asyncio
async def test_store_cleans_temp_file_on_error(monkeypatch, tmp_path) -> None:
    """При ошибке загрузки временный файл удаляется."""
    paths: list[str] = []
    real_mkstemp = tempfile.mkstemp

    def fake_mkstemp(suffix=""):
        descriptor, path = real_mkstemp(suffix=suffix, dir=tmp_path)
        paths.append(path)
        return descriptor, path

    monkeypatch.setattr(storage.tempfile, "mkstemp", fake_mkstemp)

    class _BoomS3:
        def head_object(self, Bucket, Key):
            raise ClientError({"Error": {"Code": "404"}}, "HeadObject")

        def upload_file(self, *args):
            raise RuntimeError("upload failed")

    with pytest.raises(RuntimeError):
        await storage.BookStorage(_BoomS3(), "books", 10).store([b"data"], "book.epub")

    assert paths and not any(os.path.exists(path) for path in paths)