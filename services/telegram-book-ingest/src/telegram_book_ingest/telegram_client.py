"""Адаптер Telethon: клиент из сохранённой StringSession.

Подключение к Telegram выполняется вызывающей стороной (``client.connect()``);
здесь только конструирование клиента по настройкам сервиса.
"""

from telethon import TelegramClient
from telethon.sessions import StringSession

from telegram_book_ingest.config import Settings
from telegram_book_ingest.filter import Attachment, MessageLike


def create_client(settings: Settings) -> TelegramClient:
    """Создаёт Telethon-клиент из ``TELEGRAM_SESSION`` без подключения.

    Невалидная строка сессии приводит к ``ValueError`` от ``StringSession`` —
    вызывающая сторона оборачивает это в понятную ошибку запуска.
    """
    return TelegramClient(
        StringSession(settings.telegram_session),
        settings.telegram_api_id,
        settings.telegram_api_hash,
    )


def from_telethon_message(message) -> MessageLike:
    """Преобразует сообщение Telethon в представление для фильтра книг.

    Caption берётся из текстового поля сообщения, вложение — из ``message.file``
    (имя и размер приходят из метаданных Telegram до скачивания). Сообщение без
    файла (текст, изображение) даёт пустой список вложений.
    """
    attachments: list[Attachment] = []
    file = getattr(message, "file", None)
    if file is not None:
        name = getattr(file, "name", None)
        size = getattr(file, "size", None)
        if name and size is not None:
            attachments.append(
                Attachment(
                    filename=name,
                    size_bytes=int(size),
                    mime_type=getattr(file, "mime_type", None),
                )
            )
    return MessageLike(
        caption=getattr(message, "message", None),
        date=getattr(message, "date"),
        attachments=attachments,
    )