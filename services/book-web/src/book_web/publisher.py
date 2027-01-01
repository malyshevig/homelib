"""Публикатор событий конвейера (``book.converted`` / ``book.ingested``) в RabbitMQ.

book-web — продюсер этих событий только для кнопки «повторить обработку»:
республикует книгу, не дошедшую до каталога. Потребители (book-converter,
book-metadata, book-indexer) идемпотентны по sha256, поэтому повторная
публикация безопасна: уже обработанная книга пропускается.

Трассировку не внедряем: book-web — read-mostly UI-сервис без OpenTelemetry,
потребители создадут корневой спан для события.
"""

import json
import logging
from datetime import datetime, timezone

import aio_pika

logger = logging.getLogger(__name__)

# Topic exchange конвейера импорта (durable, объявляется идемпотентно)
EXCHANGE = "homelib.ingest"
INGESTED_ROUTING_KEY = "book.ingested"
CONVERTED_ROUTING_KEY = "book.converted"
EVENT_VERSION = 1


class BookEventPublisher:
    """Публикует события ``book.converted`` и ``book.ingested`` в topic exchange."""

    def __init__(self, channel, exchange_name: str = EXCHANGE):
        self._channel = channel
        self._exchange_name = exchange_name
        self._exchange = None

    async def _ensure_exchange(self):
        if self._exchange is None:
            self._exchange = await self._channel.declare_exchange(
                self._exchange_name, aio_pika.ExchangeType.TOPIC, durable=True
            )
        return self._exchange

    async def publish_converted(
        self,
        *,
        sha256: str,
        s3_key: str,
        markdown_s3_key: str,
        fmt: str,
        caption: str | None = None,
        filename: str | None = None,
    ) -> None:
        """Публикует ``book.converted`` — повторное обогащение метаданными."""
        body = json.dumps(
            {
                "event_version": EVENT_VERSION,
                "sha256": sha256,
                "s3_key": s3_key,
                "markdown_s3_key": markdown_s3_key,
                "format": fmt,
                "converted_at": datetime.now(timezone.utc).isoformat(),
                # Название из данных Telegram для карточки без библиографии
                "caption": caption,
                # Имя исходного файла — для каталожного поиска (book-catalog)
                "filename": filename,
            },
            ensure_ascii=False,
        )
        await self._publish(CONVERTED_ROUTING_KEY, body, sha256)

    async def publish_ingested(
        self,
        *,
        sha256: str,
        s3_key: str,
        mime_type: str | None,
        filename: str | None,
        caption: str | None = None,
    ) -> None:
        """Публикует ``book.ingested`` — повторная конвертация с обогащением."""
        body = json.dumps(
            {
                "event_version": EVENT_VERSION,
                "sha256": sha256,
                "s3_key": s3_key,
                "mime_type": mime_type,
                "filename": filename,
                # Название из данных Telegram для карточки без библиографии
                "caption": caption,
            },
            ensure_ascii=False,
        )
        await self._publish(INGESTED_ROUTING_KEY, body, sha256)

    async def _publish(self, routing_key: str, body: str, sha256: str) -> None:
        exchange = await self._ensure_exchange()
        await exchange.publish(
            aio_pika.Message(body.encode("utf-8"), content_type="application/json"),
            routing_key=routing_key,
        )
        logger.info("Опубликовано событие %s для книги %s", routing_key, sha256[:12])