"""Сбор сообщений из диалогов папки: FloodWait и изоляция ошибок диалогов.

Коллектор не знает про Telegram напрямую: источник сообщений — внедряемый
``iterate(cursor) -> async iterable`` (в продакшене его создаёт :func:`telethon_iterate`).
Это позволяет тестировать обработку ``FloodWait`` и изоляцию диалогов на фейках.
"""

import asyncio
import logging
from datetime import datetime
from typing import AsyncIterable, Awaitable, Callable

from telethon.errors import FloodWaitError
from telethon.tl.types import InputMessagesFilterDocument, PeerChannel, PeerChat, PeerUser

from telegram_book_ingest.folder import FolderDialog

logger = logging.getLogger(__name__)

# iterate(cursor) -> async iterable сообщений (по возрастанию даты)
MessageIterator = Callable[[datetime | None], AsyncIterable]
# обработчик одного сообщения
MessageHandler = Callable[[object], Awaitable[None]]


def _message_date(message) -> datetime:
    """Дата сообщения; по ней обновляется курсор диалога."""
    return message.date


async def collect_dialog(
    *,
    dialog: FolderDialog,
    iterate: MessageIterator,
    cursor: datetime | None,
    on_message: MessageHandler,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    should_stop: Callable[[], bool] | None = None,
) -> datetime | None:
    """Собирает сообщения одного диалога и возвращает новый курсор.

    Старт — с сохранённого ``cursor`` (или с начала при ``None``). При
    ``FloodWaitError`` коллектор ждёт указанное число секунд и продолжает с
    последнего обработанного сообщения, не теряя курсор. Прочие ошибки
    пробрасывает вызывающему: изоляцию диалогов делает :func:`collect_dialogs`.
    """
    last_cursor = cursor
    processed = 0
    while True:
        try:
            async for message in iterate(last_cursor):
                if should_stop is not None and should_stop():
                    logger.info(
                        "Диалог %s: остановка, обработано сообщений: %d",
                        dialog.id, processed,
                    )
                    return last_cursor
                message_date = _message_date(message)
                if last_cursor is not None and message_date < last_cursor:
                    continue  # сообщение старее курсора — вне окна загрузки
                await on_message(message)
                last_cursor = message_date
                processed += 1
            logger.info(
                "Диалог %s: сбор завершён, обработано сообщений: %d, курсор: %s",
                dialog.id, processed, last_cursor,
            )
            return last_cursor
        except FloodWaitError as exc:
            logger.warning(
                "FloodWait %s с в диалоге %s: пауза и продолжение с курсора",
                exc.seconds,
                dialog.id,
            )
            await sleep(exc.seconds)
            # повтор цикла: iterate(last_cursor) продолжит с сохранённого места


async def collect_dialogs(
    *,
    dialogs: list[FolderDialog],
    process_dialog: Callable[[FolderDialog], Awaitable[object]],
    on_error: Callable[[FolderDialog, Exception], None] | None = None,
) -> dict[int, object]:
    """Обрабатывает диалоги по очереди, изолируя ошибки одного диалога.

    Ошибка одного диалога логируется и не останавливает обработку остальных
    (spec.md, «Обработка ограничений Telegram»). Возвращает результаты успешных
    диалогов по ``dialog.id``.
    """
    results: dict[int, object] = {}
    for dialog in dialogs:
        try:
            results[dialog.id] = await process_dialog(dialog)
        except Exception as exc:  # noqa: BLE001 — изоляция диалогов по спецификации
            logger.exception("Ошибка диалога %s: продолжаем с остальными", dialog.id)
            if on_error is not None:
                on_error(dialog, exc)
    return results


def _peer(dialog: FolderDialog):
    """Peer-ссылка Telethon по типу диалога."""
    if dialog.kind == "channel":
        return PeerChannel(dialog.id)
    if dialog.kind == "group":
        return PeerChat(dialog.id)
    return PeerUser(dialog.id)


def telethon_iterate(client, dialog: FolderDialog) -> MessageIterator:
    """Создаёт итератор сообщений диалога через ``client.iter_messages``.

    Порядок — по возрастанию (``reverse=True``): от старых сообщений к новым.
    Это нужно коллектору, который пропускает всё старше курсора и двигает
    курсор вперёд по мере обработки.

    ``offset_date`` здесь НЕ используется: в Telegram API он отдаёт сообщения
    «не позже» указанной даты (то есть вниз по истории), что противоречит
    обходу от курсора вперёд. Отсечение старого выполняет коллектор
    (``message_date < cursor``), поэтому итератор идёт от начала истории.

    ``filter=InputMessagesFilterDocument`` отсеивает на стороне Telegram всё,
    кроме документов: в книжных каналах это основной объём трафика (текст,
    фото, превью ссылок не несут книг). Курсор при этом двигается по
    документам — ``record_message`` обновляет его на каждом обработанном
    сообщении, а сообщения без книг на курсор не влияют.
    """
    peer = _peer(dialog)

    def iterate(cursor: datetime | None) -> AsyncIterable:
        return client.iter_messages(
            peer, reverse=True, filter=InputMessagesFilterDocument
        )

    return iterate