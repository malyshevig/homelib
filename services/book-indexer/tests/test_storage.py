"""Тесты S3-хранилища с фейковым S3-клиентом (без реальных сетевых вызовов)."""

from pathlib import Path

import pytest

from book_indexer.storage import MarkdownStorage


class FakeS3Client:
    """Фейковый boto3-клиент: download_file пишет заданное тело в файл."""

    def __init__(self, body: bytes):
        self._body = body
        self.calls: list[dict] = []

    def download_file(self, *, Bucket: str, Key: str, Filename: str) -> None:
        self.calls.append({"Bucket": Bucket, "Key": Key, "Filename": Filename})
        Path(Filename).write_bytes(self._body)


@pytest.mark.asyncio
async def test_download_markdown_returns_text(tmp_path: Path) -> None:
    """Markdown скачивается по ключу из события и возвращается как текст."""
    client = FakeS3Client("# Заголовок\n\nТекст книги.".encode("utf-8"))
    storage = MarkdownStorage(client, "homelib")

    text = await storage.download_markdown("markdown/abc.md", tmp_path / "book.md")

    assert text == "# Заголовок\n\nТекст книги."
    assert client.calls == [
        {
            "Bucket": "homelib",
            "Key": "markdown/abc.md",
            "Filename": str(tmp_path / "book.md"),
        }
    ]


@pytest.mark.asyncio
async def test_download_markdown_propagates_client_error(tmp_path: Path) -> None:
    """Ошибка S3 (например, объект не найден) пробрасывается наверх."""

    class FailingClient:
        def download_file(self, **kwargs) -> None:
            raise FileNotFoundError("NoSuchKey")

    storage = MarkdownStorage(FailingClient(), "homelib")
    with pytest.raises(FileNotFoundError):
        await storage.download_markdown("markdown/missing.md", tmp_path / "book.md")
