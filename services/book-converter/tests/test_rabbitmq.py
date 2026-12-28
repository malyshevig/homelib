"""Юнит-тесты слоя RabbitMQ с фейковым соединением/каналом."""

import json

import pytest

from book_converter.events import BookConvertedEvent
from book_converter.rabbitmq import (
    DLQ_QUEUE,
    DLX_EXCHANGE,
    BookEventPublisher,
    backoff,
    declare_topology,
    process_with_retry,
    start_consuming,
)

pytestmark = pytest.mark.asyncio


class FakeExchange:
    def __init__(self):
        self.published = []

    async def publish(self, message, routing_key, **kwargs):
        self.published.append((message, routing_key))


class FakeQueue:
    def __init__(self, name):
        self.name = name
        self.arguments = None
        self.bindings = []
        self.consumers = []

    async def bind(self, exchange, routing_key):
        self.bindings.append((exchange, routing_key))

    async def consume(self, callback, **kwargs):
        self.consumers.append(callback)


class FakeChannel:
    def __init__(self):
        self.exchanges = {}
        self.queues = {}
        self.qos = None

    async def declare_exchange(self, name, type, durable=True, **kwargs):
        exchange = FakeExchange()
        self.exchanges[name] = exchange
        return exchange

    async def declare_queue(self, name, durable=True, arguments=None, **kwargs):
        queue = FakeQueue(name)
        queue.arguments = arguments
        self.queues[name] = queue
        return queue

    async def set_qos(self, prefetch_count):
        self.qos = prefetch_count


class FakeMessage:
    def __init__(self, body=b"{}"):
        self.body = body
        self.acked = False
        self.rejected = False

    async def ack(self):
        self.acked = True

    async def reject(self, requeue=False):
        self.rejected = True


# --- backoff ---------------------------------------------------------------


async def test_backoff_is_exponential_and_capped() -> None:
    """Задержка растёт экспоненциально и ограничена сверху."""
    assert backoff(1) == 2.0
    assert backoff(2) == 4.0
    assert backoff(10) == 60.0


# --- declare_topology ------------------------------------------------------


async def test_declare_topology_sets_up_dlq_and_bindings() -> None:
    """Топология объявляет exchange, DLX, DLQ и рабочую очередь с привязками."""
    channel = FakeChannel()

    await declare_topology(channel, "homelib.ingest")

    assert "homelib.ingest" in channel.exchanges
    assert DLX_EXCHANGE in channel.exchanges
    dlq = channel.queues[DLQ_QUEUE]
    assert dlq.bindings  # DLQ привязан к DLX
    work = channel.queues["book-converter.queue"]
    assert work.arguments["x-dead-letter-exchange"] == DLX_EXCHANGE
    assert work.arguments["x-dead-letter-routing-key"] == DLQ_QUEUE
    assert any(rk == "book.ingested" for _, rk in work.bindings)


# --- BookEventPublisher ----------------------------------------------------


async def test_publish_converted_sends_to_exchange() -> None:
    """Публикация book.converted уходит в exchange с верным routing key."""
    channel = FakeChannel()
    publisher = BookEventPublisher(channel, "homelib.ingest")
    event = BookConvertedEvent.now(
        sha256="a" * 64, s3_key="books/x.epub", markdown_s3_key="markdown/x.md", format="epub"
    )

    await publisher.publish_converted(event)

    message, routing_key = channel.exchanges["homelib.ingest"].published[0]
    assert routing_key == "book.converted"
    assert json.loads(message.body)["sha256"] == "a" * 64


# --- process_with_retry ----------------------------------------------------


async def test_process_with_retry_success_acks() -> None:
    """Успешная обработка подтверждается сообщением."""
    message = FakeMessage()

    async def handler(body):
        return None

    result = await process_with_retry(message, handler, max_attempts=5)

    assert result == "processed"
    assert message.acked and not message.rejected


async def test_process_with_retry_retries_then_succeeds() -> None:
    """После сбоев и успешных повтором сообщение подтверждается."""
    message = FakeMessage()
    calls = []
    sleeps = []

    async def handler(body):
        calls.append(1)
        if len(calls) < 3:
            raise ValueError("сбой")

    async def fake_sleep(delay):
        sleeps.append(delay)

    result = await process_with_retry(message, handler, max_attempts=5, sleep=fake_sleep)

    assert result == "processed"
    assert len(calls) == 3
    assert len(sleeps) == 2  # паузы только между попытками


async def test_process_with_retry_exhausts_and_rejects() -> None:
    """После исчерпания попыток сообщение отклоняется (уходит в DLQ)."""
    message = FakeMessage()

    async def handler(body):
        raise ValueError("постоянный сбой")

    async def fake_sleep(delay):
        return None

    result = await process_with_retry(message, handler, max_attempts=3, sleep=fake_sleep)

    assert result == "dlq"
    assert message.rejected and not message.acked


# --- start_consuming -------------------------------------------------------


async def test_start_consuming_sets_qos_and_registers_consumer() -> None:
    """Потребление выставляет prefetch=1 и регистрирует обработчик."""
    channel = FakeChannel()

    async def handler(body):
        return None

    queue = await start_consuming(channel, "homelib.ingest", handler, max_attempts=5)

    assert channel.qos == 1
    assert queue.consumers