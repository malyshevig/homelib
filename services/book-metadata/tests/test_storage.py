"""Тесты S3-хранилища с фейковым S3-клиентом."""

import pytest

from book_metadata.storage import MarkdownStorage


class FakeS3Client:
    """Фейковый S3-клиент: download_file пишет заданное содержимое в файл."""

    def __init__(self, content: bytes = b"# markdown"):
        self._content = content
        self.downloaded: list[tuple[str, str]] = []

    def download_file(self, Bucket, Key, Filename):
        self.downloaded.append((Bucket, Key))
        with open(Filename, "wb") as handle:
            handle.write(self._content)


@pytest.mark.asyncio
async def test_download_markdown_returns_text(tmp_path) -> None:
    """Markdown скачивается по ключу из события, возвращается его текст."""
    client = FakeS3Client(content="# Заголовок\n\nТекст.".encode("utf-8"))
    storage = MarkdownStorage(client, "homelib")
    dest = tmp_path / "book.md"

    text = await storage.download_markdown("markdown/abc123.md", dest)

    assert text == "# Заголовок\n\nТекст."
    assert client.downloaded == [("homelib", "markdown/abc123.md")]
    assert dest.exists()
