"""Юнит-тесты слоя RabbitMQ с фейковым соединением/каналом."""

import json
from datetime import datetime, timezone

import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor, SpanExportResult

import book_metadata.rabbitmq as rabbitmq_mod
from book_metadata.events import BookMetaReadyEvent
from book_metadata.rabbitmq import (
    CONSUMER_SPAN_NAME,
    CONVERTED_ROUTING_KEY,
    DLQ_QUEUE,
    DLX_EXCHANGE,
    META_READY_ROUTING_KEY,
    QUEUE,
    MetaReadyPublisher,
    backoff,
    declare_topology,
    process_with_retry,
    start_consuming,
)
from book_metadata.tracing import inject_trace_headers

pytestmark = pytest.mark.asyncio


class _CapturingExporter:
    """Экспортёр, собирающий завершённые спаны в переданный список."""

    def __init__(self, spans: list):
        self._spans = spans

    def export(self, spans):
        self._spans.extend(spans)
        return SpanExportResult.SUCCESS

    def shutdown(self):
        pass

    def force_flush(self, timeout_millis=30000):
        return True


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
    def __init__(self, body=b"{}", headers=None):
        self.body = body
        self.headers = headers if headers is not None else {}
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
    work = channel.queues[QUEUE]
    assert work.arguments["x-dead-letter-exchange"] == DLX_EXCHANGE
    assert work.arguments["x-dead-letter-routing-key"] == DLQ_QUEUE
    assert any(rk == CONVERTED_ROUTING_KEY for _, rk in work.bindings)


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


# --- MetaReadyPublisher ----------------------------------------------------


async def test_publish_meta_ready_sends_to_exchange() -> None:
    """Публикация book.meta_ready уходит в exchange с верным routing key и телом."""
    channel = FakeChannel()
    publisher = MetaReadyPublisher(channel, "homelib.ingest")
    event = BookMetaReadyEvent(
        sha256="a" * 64,
        isbn="9780306406157",
        markdown_s3_key="markdown/x.md",
        title="Book",
        authors=["A"],
        source="openl",
        enriched_at=datetime(2026, 12, 27, tzinfo=timezone.utc),
    )

    await publisher.publish_meta_ready(event)

    message, routing_key = channel.exchanges["homelib.ingest"].published[0]
    assert routing_key == META_READY_ROUTING_KEY
    payload = json.loads(message.body)
    assert payload["sha256"] == "a" * 64
    assert payload["isbn"] == "9780306406157"
    assert payload["event_version"] == 1


# --- трассировка: внедрение и консьюмерский спан -----------------------------


async def test_publish_meta_ready_injects_traceparent() -> None:
    """publish_meta_ready внедряет traceparent в заголовки сообщения."""
    channel = FakeChannel()
    publisher = MetaReadyPublisher(channel, "homelib.ingest")
    event = BookMetaReadyEvent(
        sha256="a" * 64,
        isbn="9780306406157",
        markdown_s3_key="markdown/x.md",
        title="Book",
        authors=["A"],
        source="openl",
        enriched_at=datetime(2026, 12, 27, tzinfo=timezone.utc),
    )
    tracer = TracerProvider().get_tracer("test")

    with tracer.start_as_current_span("root"):
        await publisher.publish_meta_ready(event)

    message, routing_key = channel.exchanges["homelib.ingest"].published[0]
    assert routing_key == META_READY_ROUTING_KEY
    assert "traceparent" in message.headers


async def test_on_message_creates_consumer_span(monkeypatch) -> None:
    """on_message создаёт консьюмерский спан — потомок контекста из заголовков."""
    captured: list = []
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(_CapturingExporter(captured)))
    monkeypatch.setattr(rabbitmq_mod, "get_tracer", lambda: provider.get_tracer("test"))

    # Заголовки с контекстом продюсера (traceparent); спан продюсера завершён
    producer_tracer = TracerProvider().get_tracer("producer")
    with producer_tracer.start_as_current_span("producer") as producer_span:
        headers = inject_trace_headers({})
    producer_trace_id = producer_span.get_span_context().trace_id

    message = FakeMessage(body=b"{}", headers=headers)
    channel = FakeChannel()

    async def handler(body):
        return None

    queue = await start_consuming(channel, "homelib.ingest", handler, max_attempts=5)
    await queue.consumers[0](message)

    consumer_spans = [s for s in captured if s.name == CONSUMER_SPAN_NAME]
    assert len(consumer_spans) == 1
    # Консьюмерский спан продолжает трассу продюсера (тот же trace_id)
    assert consumer_spans[0].context.trace_id == producer_trace_id
