"""Тесты запуска: проверки book-search и модели при старте, Langfuse-колбэки и точка входа."""

import os

import langfuse.langchain as lf_langchain
import pytest

import book_rag.main as main_module
from book_rag.config import Settings
from book_rag.main import StartupError, prepare


def _settings() -> Settings:
    """Минимальный валидный конфиг для тестов (без чтения .env)."""
    return Settings(
        book_search_url="http://book-search:8085",
        opensearch_url="https://opensearch:9200",
        opensearch_user="homelib",
        opensearch_password="secret",
        _env_file=None,
    )


class _FakeResponse:
    def __init__(self, status_code: int):
        self.status_code = status_code


class _FakeCheckClient:
    """Фейк httpx.AsyncClient: управляет ответами на /healthz и /models."""

    def __init__(self, book_search_ok: bool, model_ok: bool):
        self._book_search_ok = book_search_ok
        self._model_ok = model_ok
        self.closed = False

    async def get(self, url):
        if url.endswith("/healthz"):
            return _FakeResponse(200 if self._book_search_ok else 503)
        if url.endswith("/models"):
            return _FakeResponse(200 if self._model_ok else 503)
        return _FakeResponse(404)

    async def aclose(self):
        self.closed = True


def _patch_checks(monkeypatch, book_search_ok: bool, model_ok: bool) -> _FakeCheckClient:
    """Подменяет httpx.AsyncClient фейком с заданной доступностью ресурсов."""
    fake = _FakeCheckClient(book_search_ok, model_ok)
    monkeypatch.setattr(main_module.httpx, "AsyncClient", lambda **kwargs: fake)
    return fake


@pytest.mark.asyncio
async def test_prepare_raises_when_book_search_unavailable(monkeypatch) -> None:
    """Недоступный book-search при старте — понятная StartupError."""
    fake = _patch_checks(monkeypatch, book_search_ok=False, model_ok=True)

    with pytest.raises(StartupError, match="book-search"):
        await prepare(_settings())
    assert fake.closed  # ресурсы закрыты при ошибке


@pytest.mark.asyncio
async def test_prepare_raises_when_model_unavailable(monkeypatch) -> None:
    """Недоступная модель при старте — понятная StartupError."""
    fake = _patch_checks(monkeypatch, book_search_ok=True, model_ok=False)

    with pytest.raises(StartupError, match="модель"):
        await prepare(_settings())
    assert fake.closed


@pytest.mark.asyncio
async def test_prepare_succeeds_when_resources_up(monkeypatch) -> None:
    """book-search и модель доступны — prepare возвращает агента, проверки и cleanup."""
    _patch_checks(monkeypatch, book_search_ok=True, model_ok=True)

    agent, checks, cleanup = await prepare(_settings())

    assert agent is not None
    assert set(checks) == {"book_search", "model"}
    assert callable(cleanup)


def test_main_exits_on_startup_error(monkeypatch) -> None:
    """main завершается с кодом 1 при недоступном ресурсе."""

    async def fail_run(settings):
        raise StartupError("ресурс недоступен")

    monkeypatch.setattr(main_module, "run", fail_run)
    monkeypatch.setattr(main_module, "Settings", _settings)

    with pytest.raises(SystemExit) as exc_info:
        main_module.main()
    assert exc_info.value.code == 1


# --- Langfuse-колбэки (best-effort трассировка) -----------------------------

_LANGFUSE_ENV_KEYS = ("LANGFUSE_HOST", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY")


@pytest.fixture
def clean_langfuse_env():
    """Убирает LANGFUSE_* из окружения после теста (функция выставляет их в env)."""
    saved = {key: os.environ.get(key) for key in _LANGFUSE_ENV_KEYS}
    yield
    for key, value in saved.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value


def _settings_with_langfuse() -> Settings:
    """Конфиг с ключами Langfuse (трассировка включена)."""
    return Settings(
        book_search_url="http://book-search:8085",
        opensearch_url="https://opensearch:9200",
        opensearch_user="homelib",
        opensearch_password="secret",
        langfuse_public_key="pk-lf-test",
        langfuse_secret_key="sk-lf-test",
        _env_file=None,
    )


def test_build_langfuse_callbacks_without_keys() -> None:
    """Без ключей трассировка выключена (пустой список)."""
    assert main_module._build_langfuse_callbacks(_settings()) == []


def test_build_langfuse_callbacks_with_keys(clean_langfuse_env, monkeypatch) -> None:
    """С ключами создаётся CallbackHandler; host и ключи выставляются в окружение."""
    monkeypatch.setattr(lf_langchain, "CallbackHandler", lambda: "fake-handler")

    callbacks = main_module._build_langfuse_callbacks(_settings_with_langfuse())

    assert callbacks == ["fake-handler"]
    assert os.environ["LANGFUSE_PUBLIC_KEY"] == "pk-lf-test"
    assert os.environ["LANGFUSE_SECRET_KEY"] == "sk-lf-test"
    assert os.environ["LANGFUSE_HOST"] == "http://chuk:3000"


def test_build_langfuse_callbacks_creation_failure(clean_langfuse_env, monkeypatch) -> None:
    """Ошибка создания обработчика — best-effort: пустой список, без исключения."""

    def boom():
        raise RuntimeError("ошибка langfuse")

    monkeypatch.setattr(lf_langchain, "CallbackHandler", boom)

    assert main_module._build_langfuse_callbacks(_settings_with_langfuse()) == []
