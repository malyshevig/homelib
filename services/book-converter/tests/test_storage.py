"""Юнит-тесты S3-хранилища с фейковым S3-клиентом."""

import pytest
from botocore.exceptions import ClientError

from book_converter.storage import BookStorage

pytestmark = pytest.mark.asyncio

SHA = "a" * 64


class FakeS3:
    """Фейк S3: хранит объекты в памяти и логирует head_object."""

    def __init__(self):
        self.objects: dict = {}
        self.head_calls: list = []

    def head_object(self, Bucket, Key):
        self.head_calls.append(Key)
        if Key not in self.objects:
            raise ClientError({"Error": {"Code": "404"}}, "HeadObject")
        return {}

    def download_file(self, Bucket, Key, Filename):
        with open(Filename, "wb") as handle:
            handle.write(self.objects[Key])

    def put_object(self, Bucket, Key, Body):
        self.objects[Key] = Body


@pytest.fixture
def fake_s3() -> FakeS3:
    return FakeS3()


@pytest.fixture
def storage(fake_s3) -> BookStorage:
    return BookStorage(fake_s3, "books")


async def test_markdown_key_is_deterministic(storage: BookStorage) -> None:
    """Ключ Markdown детерминирован и производен от SHA-256."""
    assert storage.markdown_key(SHA) == f"markdown/{SHA}.md"


async def test_markdown_exists_false_when_missing(
    storage: BookStorage, fake_s3: FakeS3
) -> None:
    """Отсутствующий Markdown-объект даёт False."""
    assert await storage.markdown_exists(SHA) is False
    assert fake_s3.head_calls == [f"markdown/{SHA}.md"]


async def test_upload_markdown_stores_object_and_returns_key(
    storage: BookStorage, fake_s3: FakeS3
) -> None:
    """Загрузка Markdown кладёт объект и возвращает его ключ."""
    key = await storage.upload_markdown(SHA, "# Заголовок")

    assert key == f"markdown/{SHA}.md"
    assert fake_s3.objects[key] == "# Заголовок".encode("utf-8")


async def test_markdown_exists_true_after_upload(
    storage: BookStorage,
) -> None:
    """После загрузки Markdown объект считается существующим."""
    await storage.upload_markdown(SHA, "# Заголовок")

    assert await storage.markdown_exists(SHA) is True


async def test_download_book_writes_local_file(
    storage: BookStorage, fake_s3: FakeS3, tmp_path
) -> None:
    """Скачивание книги записывает её содержимое в локальный файл."""
    fake_s3.objects["books/x.epub"] = b"book-content"
    dest = tmp_path / "book.epub"

    await storage.download_book("books/x.epub", dest)

    assert dest.read_bytes() == b"book-content"