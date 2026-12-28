"""Тесты конвейера: успех, сбой с повторами, повторная обработка (идемпотентность)."""

import pytest

from book_indexer.events import ConvertedBookEvent
from book_indexer.pipeline import process_event

_SHA256 = "a" * 64
_MARKDOWN_KEY = "markdown/a.md"
_EVENT = ConvertedBookEvent(sha256=_SHA256, markdown_s3_key=_MARKDOWN_KEY)


class FakeStorage:
    """Фейковое S3-хранилище: отдаёт заданный Markdown."""

    def __init__(self, text: str, fail: bool = False):
        self._text = text
        self._fail = fail

    async def download_markdown(self, s3_key: str, dest) -> str:
        if self._fail:
            raise ConnectionError("S3 недоступен")
        with open(dest, "w", encoding="utf-8") as file:
            file.write(self._text)
        return self._text


class FakeEmbeddings:
    """Фейковый клиент эмбеддингов: вектор на каждый чанк."""

    def __init__(self, fail_times: int = 0):
        self._fail_times = fail_times
        self.calls: list[list[str]] = []

    async def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(texts)
        if self._fail_times > 0:
            self._fail_times -= 1
            raise ConnectionError("модель недоступна")
        return [[float(index)] for index in range(len(texts))]


class FakeStore:
    """Фейковое Qdrant-хранилище: записывает порядок вызовов."""

    def __init__(self):
        self.calls: list[tuple] = []

    async def delete_by_sha256(self, sha256: str) -> None:
        self.calls.append(("delete", sha256))

    async def upsert_chunks(self, *, sha256, markdown_s3_key, chunks, vectors) -> int:
        self.calls.append(("upsert", sha256, len(chunks), len(vectors)))
        return len(chunks)


@pytest.mark.asyncio
async def test_process_event_success() -> None:
    """Успех: чанки записаны, эмбеддинги получены для всех чанков."""
    storage = FakeStorage("Первый абзац.\n\nВторой абзац.")
    embeddings = FakeEmbeddings()
    store = FakeStore()

    count = await process_event(
        _EVENT,
        storage=storage,
        embeddings=embeddings,
        store=store,
        chunk_size=2000,
        chunk_overlap=300,
    )

    assert count == 1  # короткий текст — один чанк
    assert len(embeddings.calls[0]) == 1
    assert store.calls == [("delete", _SHA256), ("upsert", _SHA256, 1, 1)]


@pytest.mark.asyncio
async def test_process_event_empty_markdown_skips_store() -> None:
    """Пустой Markdown: чанков нет, Qdrant не трогается."""
    storage = FakeStorage("   \n\n   ")
    embeddings = FakeEmbeddings()
    store = FakeStore()

    count = await process_event(
        _EVENT,
        storage=storage,
        embeddings=embeddings,
        store=store,
        chunk_size=2000,
        chunk_overlap=300,
    )

    assert count == 0
    assert embeddings.calls == []
    assert store.calls == []


@pytest.mark.asyncio
async def test_process_event_propagates_failures() -> None:
    """Сбой S3/модели пробрасывается — слой RabbitMQ повторит обработку."""
    with pytest.raises(ConnectionError):
        await process_event(
            _EVENT,
            storage=FakeStorage("текст", fail=True),
            embeddings=FakeEmbeddings(),
            store=FakeStore(),
            chunk_size=2000,
            chunk_overlap=300,
        )

    with pytest.raises(ConnectionError):
        await process_event(
            _EVENT,
            storage=FakeStorage("текст"),
            embeddings=FakeEmbeddings(fail_times=1),
            store=FakeStore(),
            chunk_size=2000,
            chunk_overlap=300,
        )


@pytest.mark.asyncio
async def test_process_event_repeat_replaces_chunks() -> None:
    """Повторная обработка: старые чанки удаляются перед записью новых."""
    storage = FakeStorage("Абзац один.\n\n" + "длинный " * 500)
    embeddings = FakeEmbeddings()
    store = FakeStore()

    first = await process_event(
        _EVENT,
        storage=storage,
        embeddings=embeddings,
        store=store,
        chunk_size=1000,
        chunk_overlap=100,
    )
    second = await process_event(
        _EVENT,
        storage=storage,
        embeddings=embeddings,
        store=store,
        chunk_size=1000,
        chunk_overlap=100,
    )

    assert first == second > 1
    # Каждый прогон: сначала delete, затем upsert — дубликаты исключены
    assert store.calls == [
        ("delete", _SHA256),
        ("upsert", _SHA256, first, first),
        ("delete", _SHA256),
        ("upsert", _SHA256, second, second),
    ]
