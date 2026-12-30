"""Слой RabbitMQ сервиса book-metadata.

Топология: рабочая очередь привязана к topic exchange ``homelib.ingest``
(routing key ``book.converted``); у рабочей очереди задан dead-letter exchange,
поэтому отклонённое сообщение (``reject(requeue=False)``) RabbitMQ штатно
маршрутизирует в DLQ ``book-metadata.dlq``.

Повторы при сбое выполняются на уровне приложения (ограниченный цикл с
экспоненциальным backoff) — это проще и надёжнее, чем перепубликация со
счётчиком в заголовках, которую не поддерживает ``Exchange.publish`` aio-pika
(тот же подход, что в сервисе book-converter). Сервис событий не публикует —
результат только в базе данных.
"""

import asyncio
import logging

import aio_pika
from opentelemetry.trace import SpanKind

from book_metadata.events import BookMetaReadyEvent
from book_metadata.tracing import extract_context, get_tracer, inject_trace_headers

logger = logging.getLogger(__name__)

# Имена очередей и exchange
QUEUE = "book-metadata.queue"
DLQ_QUEUE = "book-metadata.dlq"
DLX_EXCHANGE = "book-metadata.dlx"
# Routing key в exchange homelib.ingest — событие, которое потребляет сервис
CONVERTED_ROUTING_KEY = "book.converted"
# Routing key события, которое публикует сервис
META_READY_ROUTING_KEY = "book.meta_ready"
# Имя консьюмерского спана обработки события
CONSUMER_SPAN_NAME = "book-metadata.process"


class MetaReadyPublisher:
    """Публикатор события ``book.meta_ready`` в topic exchange."""

    def __init__(self, channel, exchange_name: str):
        self._channel = channel
        self._exchange_name = exchange_name
        self._exchange = None

    async def _ensure_exchange(self):
        if self._exchange is None:
            self._exchange = await self._channel.declare_exchange(
                self._exchange_name, aio_pika.ExchangeType.TOPIC, durable=True
            )
        return self._exchange

    async def publish_meta_ready(self, event: BookMetaReadyEvent) -> None:
        exchange = await self._ensure_exchange()
        # В заголовки внедряем контекст трассировки, чтобы консьюмеры продолжили
        # трассу книги (единый trace_id во всём конвейере).
        await exchange.publish(
            aio_pika.Message(
                event.to_json().encode("utf-8"),
                content_type="application/json",
                headers=inject_trace_headers({}),
            ),
            routing_key=META_READY_ROUTING_KEY,
        )


def backoff(attempt: int) -> float:
    """Экспоненциальная задержка между попытками с ограничением сверху."""
    return min(2.0**attempt, 60.0)


async def declare_topology(
    channel,
    exchange_name: str,
    queue_name: str = QUEUE,
    dlq_name: str = DLQ_QUEUE,
    dlx_name: str = DLX_EXCHANGE,
):
    """Идемпотентно объявляет exchange, DLX, DLQ, рабочую очередь и привязки.

    Рабочая очередь получает аргументы dead-lettering, поэтому отклонённое
    сообщение уходит в DLQ. Возвращает объект рабочей очереди.
    """
    exchange = await channel.declare_exchange(
        exchange_name, aio_pika.ExchangeType.TOPIC, durable=True
    )
    dlx = await channel.declare_exchange(
        dlx_name, aio_pika.ExchangeType.DIRECT, durable=True
    )
    dlq = await channel.declare_queue(dlq_name, durable=True)
    await dlq.bind(dlx, routing_key=dlq_name)
    queue = await channel.declare_queue(
        queue_name,
        durable=True,
        arguments={
            "x-dead-letter-exchange": dlx_name,
            "x-dead-letter-routing-key": dlq_name,
        },
    )
    await queue.bind(exchange, routing_key=CONVERTED_ROUTING_KEY)
    return queue


async def process_with_retry(message, handler, max_attempts: int, sleep=asyncio.sleep):
    """Обрабатывает сообщение с ограниченными повторами.

    ``handler`` — асинхронная функция обработки тела сообщения; при успехе или
    осознанном пропуске она завершается штатно, при сбое бросает исключение.
    Успех подтверждается (ack); после исчерпания попыток сообщение отклоняется
    (``reject(requeue=False)``) и уходит в DLQ через dead-letter exchange.
    """
    for attempt in range(1, max_attempts + 1):
        try:
            await handler(message.body)
            await message.ack()
            return "processed"
        except Exception as exc:  # noqa: BLE001 — любой сбой = повод для повтора
            logger.warning(
                "Попытка %s/%s обработки не удалась: %s", attempt, max_attempts, exc
            )
            if attempt < max_attempts:
                await sleep(backoff(attempt))
    await message.reject(requeue=False)
    return "dlq"


async def start_consuming(channel, exchange_name: str, handler, max_attempts: int):
    """Объявляет топологию и запускает потребление с указанной обработкой."""
    await channel.set_qos(prefetch_count=1)
    queue = await declare_topology(channel, exchange_name)

    async def on_message(message):
        # Продолжаем трассу книги: извлекаем контекст из заголовков сообщения и
        # создаём консьюмерский спан в его рамках (единый trace_id во всём конвейере).
        ctx = extract_context(message.headers)
        with get_tracer().start_as_current_span(
            CONSUMER_SPAN_NAME, context=ctx, kind=SpanKind.CONSUMER
        ):
            await process_with_retry(message, handler, max_attempts)

    await queue.consume(on_message)
    return queue
