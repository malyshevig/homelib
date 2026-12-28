"""Тесты запуска: проверки внешних ресурсов при старте и в readiness."""

import json

import pytest

import book_indexer.main as main_module
from book_indexer.config import Settings
from book_indexer.main import (
    StartupError,
    _check_rabbitmq,
    _check_s3,
    handle_converted_event,
    prepare,
)

pytestmark = pytest.mark.asyncio


def _settings() -> Settings:
    """Минимальный валидный конфиг для тестов (без чтения .env)."""
    return Settings(
        rabbitmq_url="amqp://guest:guest@rabbit:5672/",
        s3_endpoint_url="http://minio:9000",
        s3_bucket="books",
        s3_access_key="key",
        s3_secret_key="secret",
        embeddings_url="http://model:8001/v1",
        qdrant_url="http://qdrant:6333",
        _env_file=None,
    )


class _S3Client:
    """Фейк S3-клиента: head_bucket либо успех, либо ошибка."""

    def __init__(self, fail: bool = False):
        self.fail = fail

    def head_bucket(self, Bucket):
        if self.fail:
            raise RuntimeError("bucket unavailable")
        return {}


class _Connection:
    """Фейк соединения RabbitMQ с настраиваемым флагом закрытия."""

    def __init__(self, closed: bool = False):
        self.is_closed = closed


class _QdrantClient:
    """Фейк AsyncQdrantClient: коллекция и пинг настраиваются."""

    def __init__(self, *, ping_ok: bool = True, exists: bool = True):
        self._ping_ok = ping_ok
        self._exists = exists
        self.created = []
        self.closed = False

    async def get_collections(self):
        if not self._ping_ok:
            raise ConnectionError("qdrant down")

    async def collection_exists(self, collection_name: str) -> bool:
        return self._exists

    async def create_collection(self, collection_name: str, *, vectors_config) -> None:
        self.created.append(collection_name)
        self._exists = True

    async def close(self) -> None:
        self.closed = True


class _Embeddings:
    """Фейк клиента эмбеддингов: доступность настраивается."""

    def __init__(self, available: bool = True):
        self._available = available
        self.closed = False

    async def check_available(self) -> bool:
        return self._available

    async def aclose(self) -> None:
        self.closed = True


def _patch_prepare_deps(monkeypatch, qdrant_client, embeddings) -> None:
    """Ставит фейки S3/RabbitMQ/Qdrant/модели для теста prepare."""
    monkeypatch.setattr(main_module, "_make_s3_client", lambda s: _S3Client())

    async def ok_connect(url):
        return _Connection()

    monkeypatch.setattr(main_module.aio_pika, "connect_robust", ok_connect)
    monkeypatch.setattr(
        main_module, "_make_qdrant_client", lambda s: qdrant_client
    )
    monkeypatch.setattr(
        main_module, "_make_embeddings_client", lambda s: embeddings
    )


# --- health-проверки -------------------------------------------------------


async def test_check_s3_true_when_bucket_exists() -> None:
    assert await _check_s3(_S3Client(), "books") is True


async def test_check_s3_false_when_unavailable() -> None:
    assert await _check_s3(_S3Client(fail=True), "books") is False


async def test_check_rabbitmq_true_when_open() -> None:
    assert await _check_rabbitmq(_Connection(closed=False)) is True


async def test_check_rabbitmq_false_when_closed() -> None:
    assert await _check_rabbitmq(_Connection(closed=True)) is False


# --- prepare: проверки ресурсов и создание коллекции ------------------------


async def test_prepare_raises_when_s3_unavailable(monkeypatch) -> None:
    """Недоступный бакет S3 при старте — понятная StartupError."""
    monkeypatch.setattr(
        main_module, "_make_s3_client", lambda s: _S3Client(fail=True)
    )
    with pytest.raises(StartupError, match="Бакет S3"):
        await prepare(_settings())


async def test_prepare_raises_when_rabbitmq_unavailable(monkeypatch) -> None:
    """Недоступный RabbitMQ при старте — понятная StartupError."""
    monkeypatch.setattr(main_module, "_make_s3_client", lambda s: _S3Client())

    async def fail_connect(url):
        raise ConnectionError("rabbit down")

    monkeypatch.setattr(main_module.aio_pika, "connect_robust", fail_connect)
    with pytest.raises(StartupError, match="RabbitMQ"):
        await prepare(_settings())


async def test_prepare_raises_when_qdrant_unavailable(monkeypatch) -> None:
    """Недоступный Qdrant при старте — понятная StartupError."""
    monkeypatch.setattr(main_module, "_make_s3_client", lambda s: _S3Client())

    async def ok_connect(url):
        return _Connection()

    monkeypatch.setattr(main_module.aio_pika, "connect_robust", ok_connect)
    qdrant = _QdrantClient(ping_ok=False)
    embeddings = _Embeddings()
    monkeypatch.setattr(main_module, "_make_qdrant_client", lambda s: qdrant)
    monkeypatch.setattr(main_module, "_make_embeddings_client", lambda s: embeddings)

    with pytest.raises(StartupError, match="Qdrant"):
        await prepare(_settings())
    # Ресурсы закрыты при ошибке подготовки
    assert qdrant.closed and embeddings.closed


async def test_prepare_raises_when_model_unavailable(monkeypatch) -> None:
    """Недоступный сервис модели при старте — понятная StartupError."""
    monkeypatch.setattr(main_module, "_make_s3_client", lambda s: _S3Client())

    async def ok_connect(url):
        return _Connection()

    monkeypatch.setattr(main_module.aio_pika, "connect_robust", ok_connect)
    qdrant = _QdrantClient()
    embeddings = _Embeddings(available=False)
    monkeypatch.setattr(main_module, "_make_qdrant_client", lambda s: qdrant)
    monkeypatch.setattr(main_module, "_make_embeddings_client", lambda s: embeddings)

    with pytest.raises(StartupError, match="модели эмбеддингов"):
        await prepare(_settings())
    assert qdrant.closed and embeddings.closed


async def test_prepare_creates_collection_when_missing(monkeypatch) -> None:
    """Коллекции нет при старте — prepare создаёт её идемпотентно."""
    qdrant = _QdrantClient(exists=False)
    embeddings = _Embeddings()
    _patch_prepare_deps(monkeypatch, qdrant, embeddings)

    connection, s3_client, store, emb = await prepare(_settings())

    assert connection is not None
    assert qdrant.created == ["homelib"]
    assert store is not None and emb is embeddings


async def test_prepare_succeeds_when_all_resources_up(monkeypatch) -> None:
    """Все ресурсы доступны — prepare успешен, коллекция не пересоздаётся."""
    qdrant = _QdrantClient(exists=True)
    embeddings = _Embeddings()
    _patch_prepare_deps(monkeypatch, qdrant, embeddings)

    connection, s3_client, store, emb = await prepare(_settings())

    assert connection is not None
    assert qdrant.created == []
    assert emb is embeddings


# --- handle_converted_event -------------------------------------------------


class _FakePipelineStore:
    """Фейк хранилища Qdrant для теста обработчика."""

    def __init__(self):
        self.calls = []

    async def delete_by_sha256(self, sha256):
        self.calls.append(("delete", sha256))

    async def upsert_chunks(self, *, sha256, markdown_s3_key, chunks, vectors):
        self.calls.append(("upsert", sha256, len(chunks)))
        return len(chunks)


_BODY = json.dumps(
    {"sha256": "a" * 64, "markdown_s3_key": "markdown/a.md"}
).encode()


class _FakeStorage:
    async def download_markdown(self, s3_key, dest):
        with open(dest, "w", encoding="utf-8") as file:
            file.write("Текст книги.")
        return "Текст книги."


class _FakeEmbeddings:
    async def embed(self, texts):
        return [[0.0] for _ in texts]


async def test_handle_converted_event_indexes_book() -> None:
    """Обработчик разбирает событие и передаёт его в конвейер."""
    store = _FakePipelineStore()

    count = await handle_converted_event(
        _BODY,
        storage=_FakeStorage(),
        embeddings=_FakeEmbeddings(),
        store=store,
        chunk_size=2000,
        chunk_overlap=300,
    )

    assert count == 1
    assert store.calls == [("delete", "a" * 64), ("upsert", "a" * 64, 1)]
