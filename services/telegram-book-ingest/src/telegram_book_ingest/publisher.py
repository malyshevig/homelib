"""Публикация событий о книгах в RabbitMQ.

Контракт события — JSON (``event_version: 1``). Публикация идёт в durable
topic exchange ``homelib.ingest`` с routing key ``book.ingested`` и publisher
confirms. При сбое брокера событие повторяется с backoff; после
``MAX_ATTEMPTS`` попыток фиксируется авария и бросается ``PublishError``,
которая останавливает сервис.
"""

import asyncio
import json
import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

import aio_pika

from telegram_book_ingest.tracing import inject_trace_headers

logger = logging.getLogger(__name__)

EXCHANGE = "homelib.ingest"
ROUTING_KEY = "book.ingested"
EVENT_VERSION = 1
MAX_ATTEMPTS = 10


class PublishError(Exception):
    """Публикация не удалась после всех попыток — сервис останавливается."""


@dataclass(frozen=True)
class BookEvent:
    """Событие о загруженной книге для потребителей."""

    dialog_id: int
    dialog_title: str | None
    dialog_type: str
    message_id: int
    message_date: datetime
    caption: str | None
    filename: str
    mime_type: str | None
    size_bytes: int
    sha256: str
    s3_key: str
    ingested_at: datetime

    def to_json(self) -> str:
        """Сериализует событие в JSON с ISO-датами и версией контракта."""
        return json.dumps(
            {
                "event_version": EVENT_VERSION,
                "dialog_id": self.dialog_id,
                "dialog_title": self.dialog_title,
                "dialog_type": self.dialog_type,
                "message_id": self.message_id,
                "message_date": self.message_date.isoformat(),
                "caption": self.caption,
                "filename": self.filename,
                "mime_type": self.mime_type,
                "size_bytes": self.size_bytes,
                "sha256": self.sha256,
                "s3_key": self.s3_key,
                "ingested_at": self.ingested_at.isoformat(),
            },
            ensure_ascii=False,
        )


class MessageSender(Protocol):
    """Минимальный интерфейс отправки сообщения в брокер."""

    async def send(self, routing_key: str, body: bytes) -> None: ...


class BookPublisher:
    """Публикатор событий с повторами, backoff и лимитом попыток."""

    def __init__(
        self,
        sender: MessageSender,
        *,
        max_attempts: int = MAX_ATTEMPTS,
        sleep=asyncio.sleep,
    ):
        self._sender = sender
        self._max_attempts = max_attempts
        self._sleep = sleep

    async def publish(self, event: BookEvent) -> None:
        """Публикует событие; после лимита попыток бросает ``PublishError``."""
        body = event.to_json().encode("utf-8")
        for attempt in range(1, self._max_attempts + 1):
            try:
                await self._sender.send(ROUTING_KEY, body)
                logger.info("Событие опубликовано: %s", event.s3_key)
                return
            except Exception as exc:  # noqa: BLE001 — любая ошибка сети/брокера
                logger.warning(
                    "Публикация %s не удалась (попытка %s/%s): %s",
                    event.s3_key,
                    attempt,
                    self._max_attempts,
                    exc,
                )
                if attempt < self._max_attempts:
                    await self._sleep(self._backoff(attempt))
        logger.critical(
            "Публикация %s не удалась после %s попыток — остановка сервиса",
            event.s3_key,
            self._max_attempts,
        )
        raise PublishError(f"Не удалось опубликовать {event.s3_key}")

    @staticmethod
    def _backoff(attempt: int) -> float:
        """Экспоненциальная задержка с ограничением сверху."""
        return min(2.0**attempt, 60.0)


class AioPikaSender:
    """Отправитель через aio-pika: durable exchange и publisher confirms."""

    def __init__(self, channel, exchange_name: str = EXCHANGE):
        self._channel = channel
        self._exchange_name = exchange_name
        self._exchange = None

    async def _ensure_exchange(self):
        if self._exchange is None:
            # Publisher confirms в aio-pika 10.x включены по умолчанию
            # (publisher_confirms=True у канала); метод confirm_delivery()
            # из старого API удалён, exchange просто объявляем.
            self._exchange = await self._channel.declare_exchange(
                self._exchange_name, aio_pika.ExchangeType.TOPIC, durable=True
            )

    async def send(self, routing_key: str, body: bytes) -> None:
        await self._ensure_exchange()
        # Внедряем текущий контекст трассировки в заголовки сообщения (W3C
        # Trace Context), чтобы консьюмеры продолжили трассу книги.
        message = aio_pika.Message(body, headers=inject_trace_headers({}))
        await self._exchange.publish(message, routing_key=routing_key)