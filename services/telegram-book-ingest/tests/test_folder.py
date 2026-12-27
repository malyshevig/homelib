"""Тесты поиска папки чатов: найден, не найден, пуст, перечитывание состава."""

import pytest

from telegram_book_ingest.folder import (
    FolderDialog,
    FolderEmpty,
    FolderNotFound,
    find_folder,
    list_folder_dialogs,
)

pytestmark = pytest.mark.asyncio


class _Peer:
    """Фейк peer-ссылки Telegram."""

    def __init__(self, channel_id=None, chat_id=None, user_id=None):
        if channel_id is not None:
            self.channel_id = channel_id
        if chat_id is not None:
            self.chat_id = chat_id
        if user_id is not None:
            self.user_id = user_id


class _FolderPeer:
    """Фейк обёртки FolderPeer с вложенным peer."""

    def __init__(self, peer):
        self.peer = peer


class _Folder:
    """Фейк фильтра диалогов (папки)."""

    def __init__(self, title, pinned_peers=None, include_peers=None):
        self.title = title
        self.pinned_peers = pinned_peers or []
        self.include_peers = include_peers or []


class _Result:
    """Фейк результата GetDialogFiltersRequest."""

    def __init__(self, filters):
        self.filters = filters


class _FakeExecutor:
    """Фейк исполнителя запросов: отдаёт заданный результат, считает вызовы."""

    def __init__(self, result):
        self.result = result
        self.calls = 0

    async def __call__(self, request):
        self.calls += 1
        return self.result


def _executor_with(folder_title, peers):
    """Исполнитель с одной папкой и указанными peer-ссылками."""
    return _FakeExecutor(_Result([_Folder(folder_title, include_peers=peers)]))


async def test_find_folder_returns_matching_filter() -> None:
    """Поиск папки по названию возвращает найденный фильтр."""
    executor = _executor_with("books", [_Peer(channel_id=10)])

    folder = await find_folder(executor, "books")

    assert folder.title == "books"
    assert executor.calls == 1


async def test_folder_not_found_raises() -> None:
    """Нет папки с таким названием — FolderNotFound."""
    executor = _executor_with("books", [_Peer(channel_id=10)])

    with pytest.raises(FolderNotFound):
        await find_folder(executor, "other")


async def test_folder_empty_raises() -> None:
    """Папка есть, но диалогов нет — FolderEmpty."""
    executor = _executor_with("books", [])

    with pytest.raises(FolderEmpty):
        await list_folder_dialogs(executor, "books")


async def test_list_folder_dialogs_extracts_peers() -> None:
    """Диалоги извлекаются из pinned/include и получают верный тип."""
    executor = _FakeExecutor(
        _Result(
            [
                _Folder(
                    "books",
                    pinned_peers=[_Peer(channel_id=10)],
                    include_peers=[_FolderPeer(_Peer(chat_id=20)), _Peer(user_id=30)],
                )
            ]
        )
    )

    dialogs = await list_folder_dialogs(executor, "books")

    assert dialogs == [
        FolderDialog(id=10, kind="channel"),
        FolderDialog(id=20, kind="group"),
        FolderDialog(id=30, kind="private"),
    ]


async def test_list_folder_dialogs_deduplicates() -> None:
    """Один и тот же peer в закреплённых и обычных не дублируется."""
    executor = _executor_with("books", [_Peer(channel_id=10), _FolderPeer(_Peer(channel_id=10))])

    dialogs = await list_folder_dialogs(executor, "books")

    assert dialogs == [FolderDialog(id=10, kind="channel")]


async def test_reread_reflects_folder_changes() -> None:
    """Повторный вызов перечитывает состав папки и видит изменения."""
    executor = _executor_with("books", [_Peer(channel_id=10)])
    assert await list_folder_dialogs(executor, "books") == [FolderDialog(id=10, kind="channel")]

    # состав папки изменился: добавился новый канал
    executor.result = _Result([_Folder("books", include_peers=[_Peer(channel_id=10), _Peer(channel_id=11)])])
    dialogs = await list_folder_dialogs(executor, "books")

    assert dialogs == [FolderDialog(id=10, kind="channel"), FolderDialog(id=11, kind="channel")]
    assert executor.calls == 2


class _TextWithEntities:
    """Фейк Telethon TextWithEntities: заголовок как объект с .text."""

    def __init__(self, text):
        self.text = text


async def test_find_folder_case_insensitive_with_text_entities() -> None:
    """TextWithEntities-заголовок и другой регистр всё равно находятся."""
    folder = _Folder(_TextWithEntities("Books"))
    executor = _FakeExecutor(_Result([folder]))

    assert await find_folder(executor, "books") is folder