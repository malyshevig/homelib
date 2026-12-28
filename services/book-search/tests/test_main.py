"""Тесты запуска: проверки внешних ресурсов и наличие коллекции при старте."""

import pytest

import book_search.main as main_module
from book_search.config import Settings
from book_search.main import StartupError, prepare


def _settings() -> Settings:
    """Минимальный валидный конфиг для тестов (без чтения .env)."""
    return Settings(
        embeddings_url="http://model:8001/v1",
        qdrant_url="http://qdrant:6333",
        _env_file=None,
    )


class _QdrantClient:
    """Фейк AsyncQdrantClient: пинг, коллекция и закрытие настраиваются."""

    def __init__(self, *, ping_ok: bool = True, exists: bool = True):
        self._ping_ok = ping_ok
        self._exists = exists
        self.closed = False

    async def get_collections(self):
        if not self._ping_ok:
            raise ConnectionError("qdrant down")

    async def collection_exists(self, collection_name: str) -> bool:
        return self._exists

    async def close(self) -> None:
        self.closed = True


class _Embeddings:
    """Фейк клиента эмбеддингов: доступность и закрытие настраиваются."""

    def __init__(self, available: bool = True):
        self._available = available
        self.closed = False

    async def check_available(self) -> bool:
        return self._available

    async def aclose(self) -> None:
        self.closed = True


def _patch(monkeypatch, qdrant, embeddings) -> None:
    """Ставит фейки Qdrant и модели для теста prepare."""
    monkeypatch.setattr(main_module, "_make_qdrant_client", lambda s: qdrant)
    monkeypatch.setattr(main_module, "_make_embeddings_client", lambda s: embeddings)


# --- prepare: проверки ресурсов и коллекции ---------------------------------


@pytest.mark.asyncio
async def test_prepare_raises_when_model_unavailable(monkeypatch) -> None:
    """Недоступный bge-m3 при старте — понятная StartupError."""
    qdrant = _QdrantClient()
    embeddings = _Embeddings(available=False)
    _patch(monkeypatch, qdrant, embeddings)

    with pytest.raises(StartupError, match="модели эмбеддингов"):
        await prepare(_settings())
    # Ресурсы закрыты при ошибке подготовки
    assert qdrant.closed and embeddings.closed


@pytest.mark.asyncio
async def test_prepare_raises_when_qdrant_unavailable(monkeypatch) -> None:
    """Недоступный Qdrant при старте — понятная StartupError."""
    qdrant = _QdrantClient(ping_ok=False)
    embeddings = _Embeddings()
    _patch(monkeypatch, qdrant, embeddings)

    with pytest.raises(StartupError, match="Qdrant"):
        await prepare(_settings())
    assert qdrant.closed and embeddings.closed


@pytest.mark.asyncio
async def test_prepare_raises_when_collection_missing(monkeypatch) -> None:
    """Отсутствие коллекции — StartupError со ссылкой на book-indexer."""
    qdrant = _QdrantClient(exists=False)
    embeddings = _Embeddings()
    _patch(monkeypatch, qdrant, embeddings)

    with pytest.raises(StartupError, match="book-indexer"):
        await prepare(_settings())
    assert qdrant.closed and embeddings.closed


@pytest.mark.asyncio
async def test_prepare_succeeds_when_all_resources_up(monkeypatch) -> None:
    """Все ресурсы доступны и коллекция есть — prepare успешен."""
    qdrant = _QdrantClient(exists=True)
    embeddings = _Embeddings()
    _patch(monkeypatch, qdrant, embeddings)

    store, emb = await prepare(_settings())

    assert store is not None
    assert emb is embeddings
    # Успех — ресурсы не закрываются
    assert not qdrant.closed and not embeddings.closed


# --- main: точка входа ------------------------------------------------------


def test_main_exits_on_startup_error(monkeypatch) -> None:
    """main завершается с кодом 1 при недоступном ресурсе."""

    async def fail_run(settings):
        raise StartupError("ресурс недоступен")

    monkeypatch.setattr(main_module, "run", fail_run)
    monkeypatch.setattr(main_module, "Settings", _settings)

    with pytest.raises(SystemExit) as exc_info:
        main_module.main()
    assert exc_info.value.code == 1
