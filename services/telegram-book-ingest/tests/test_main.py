"""Тесты запуска: проверка миграций и разбор папки чатов."""

import os

import pytest

from telegram_book_ingest.config import Settings
from telegram_book_ingest.main import StartupError, check_migrations, resolve_dialogs

pytestmark = pytest.mark.asyncio


def _settings(folder: str = "books") -> Settings:
    """Минимальный валидный конфиг с заданной папкой."""
    return Settings(
        telegram_api_id=1,
        telegram_api_hash="hash",
        telegram_session="session",
        telegram_folder=folder,
        database_url="postgresql+asyncpg://db:5432/homelib",
        s3_endpoint_url="http://minio:9000",
        s3_bucket="books",
        s3_access_key="key",
        s3_secret_key="secret",
        rabbitmq_url="amqp://rabbit:5672/",
        book_cards_url="http://book-cards:8081",
        max_file_size_mb=100,
    )


class _FakeResult:
    def __init__(self, filters):
        self.filters = filters


class _FakeFolder:
    def __init__(self, title, peers):
        self.title = title
        self.pinned_peers = []
        self.include_peers = peers


class _Peer:
    def __init__(self, channel_id):
        self.channel_id = channel_id


class _FakeExecutor:
    def __init__(self, result):
        self.result = result

    async def __call__(self, request):
        return self.result


async def test_check_migrations_applied() -> None:
    """На базе с alembic_version проверка миграций проходит."""
    url = os.environ.get("DATABASE_URL")
    if not url:
        pytest.skip("DATABASE_URL не задан")

    await check_migrations(url)  # не должно бросить StartupError


class _MissingTableEngine:
    """Движок, на котором запрос к alembic_version падает (таблицы нет)."""

    def connect(self):
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def execute(self, statement):
        raise Exception('relation "alembic_version" does not exist')

    async def dispose(self):
        return None


async def test_check_migrations_missing_raises(monkeypatch) -> None:
    """Если миграций нет, check_migrations указывает команду alembic upgrade head."""
    import telegram_book_ingest.main as main_module

    monkeypatch.setattr(main_module, "create_async_engine", lambda url: _MissingTableEngine())

    with pytest.raises(StartupError, match="alembic upgrade head"):
        await check_migrations("postgresql+asyncpg://db:5432/homelib")


async def test_resolve_dialogs_returns_folder_dialogs() -> None:
    """Папка найдена и непуста — возвращаются её диалоги."""
    executor = _FakeExecutor(_FakeResult([_FakeFolder("books", [_Peer(10)])]))

    dialogs = await resolve_dialogs(_settings("books"), executor)

    assert [d.id for d in dialogs] == [10]


async def test_resolve_dialogs_not_found_raises() -> None:
    """Папки нет — понятная StartupError."""
    executor = _FakeExecutor(_FakeResult([_FakeFolder("other", [_Peer(10)])]))

    with pytest.raises(StartupError, match="не найдена"):
        await resolve_dialogs(_settings("books"), executor)


async def test_resolve_dialogs_empty_raises() -> None:
    """Папка пуста — понятная StartupError."""
    executor = _FakeExecutor(_FakeResult([_FakeFolder("books", [])]))

    with pytest.raises(StartupError, match="не содержит диалогов"):
        await resolve_dialogs(_settings("books"), executor)