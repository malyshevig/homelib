"""Тесты коллектора: продолжение после FloodWait и изоляция ошибок диалогов."""

from datetime import datetime, timedelta, timezone

import pytest
from telethon.errors import FloodWaitError
from telethon.tl.types import InputMessagesFilterDocument, PeerChannel

from telegram_book_ingest.collector import (
    collect_dialog,
    collect_dialogs,
    telethon_iterate,
)
from telegram_book_ingest.folder import FolderDialog

pytestmark = pytest.mark.asyncio

BASE = datetime(2026, 1, 1, tzinfo=timezone.utc)


class _Msg:
    """Фейк сообщения с датой."""

    def __init__(self, date):
        self.date = date


M0, M1, M2, M3 = (_Msg(BASE + timedelta(hours=i)) for i in range(4))


class _FloodIterator:
    """Итератор, один раз бросающий FloodWait после N выданных сообщений."""

    def __init__(self, messages, flood_at, seconds):
        self.messages = messages
        self.flood_at = flood_at
        self.seconds = seconds
        self.calls: list = []

    def __call__(self, cursor):
        self.calls.append(cursor)
        return self._gen(cursor, first_call=len(self.calls) == 1)

    async def _gen(self, cursor, first_call):
        emitted = 0
        for message in self.messages:
            if cursor is not None and message.date <= cursor:
                continue
            if first_call and emitted == self.flood_at:
                raise FloodWaitError(None, self.seconds)
            yield message
            emitted += 1


async def test_collect_dialog_resumes_after_flood_wait() -> None:
    """После FloodWait коллектор ждёт задержку и продолжает с курсора, без дублей."""
    iterate = _FloodIterator([M0, M1, M2, M3], flood_at=2, seconds=42)
    processed: list = []
    slept: list = []

    async def on_message(message):
        processed.append(message)

    async def sleep(seconds):
        slept.append(seconds)

    cursor = await collect_dialog(
        dialog=FolderDialog(id=1, kind="channel"),
        iterate=iterate,
        cursor=None,
        on_message=on_message,
        sleep=sleep,
    )

    assert slept == [42]
    assert processed == [M0, M1, M2, M3]
    assert cursor == M3.date
    # второй проход начат с курсора последнего обработанного сообщения
    assert iterate.calls == [None, M1.date]


async def test_collect_dialogs_isolates_errors() -> None:
    """Ошибка одного диалога не останавливает обработку остальных."""
    dialogs = [FolderDialog(id=i, kind="channel") for i in (1, 2, 3)]
    seen: list = []
    errors: list = []

    async def process(dialog):
        seen.append(dialog.id)
        if dialog.id == 2:
            raise RuntimeError("boom")
        return f"ok-{dialog.id}"

    results = await collect_dialogs(
        dialogs=dialogs,
        process_dialog=process,
        on_error=lambda dialog, exc: errors.append(dialog.id),
    )

    assert seen == [1, 2, 3]
    assert results == {1: "ok-1", 3: "ok-3"}
    assert errors == [2]


class _FakeClient:
    """Фейк Telethon-клиента, записывающий вызовы iter_messages."""

    def __init__(self):
        self.calls: list = []

    def iter_messages(self, peer, offset_date=None, reverse=None, filter=None):
        self.calls.append((peer, offset_date, reverse, filter))
        return self._empty()

    async def _empty(self):
        return
        yield  # делает метод асинхронным генератором


async def test_telethon_iterate_wires_iter_messages() -> None:
    """telethon_iterate вызывает iter_messages с peer, reverse=True и фильтром документов.

    offset_date не передаётся: он срезал бы сообщения «не позже» курсора (обход
    вниз по истории), что противоречит обходу от курсора вперёд.
    filter=InputMessagesFilterDocument отсекает не-документы на стороне Telegram.
    """
    client = _FakeClient()
    iterate = telethon_iterate(client, FolderDialog(id=42, kind="channel"))
    cursor = BASE

    async for _ in iterate(cursor):
        pass

    peer, offset, reverse, msg_filter = client.calls[0]
    assert isinstance(peer, PeerChannel)
    assert peer.channel_id == 42
    assert offset is None
    assert reverse is True
    # Telethon ожидает класс фильтра (внутри вызывает filter()), а не экземпляр
    assert msg_filter is InputMessagesFilterDocument