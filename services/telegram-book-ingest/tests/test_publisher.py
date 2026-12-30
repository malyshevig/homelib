"""Тесты публикатора: успешная отправка, повторы и остановка после лимита."""

import json
from datetime import datetime, timezone

import pytest
from opentelemetry.sdk.trace import TracerProvider

from telegram_book_ingest.publisher import (
    ROUTING_KEY,
    AioPikaSender,
    BookEvent,
    BookPublisher,
    PublishError,
)

DATE = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)


def _event() -> BookEvent:
    """Тестовое событие с фиксированными полями."""
    return BookEvent(
        dialog_id=42,
        dialog_title="Books",
        dialog_type="channel",
        message_id=7,
        message_date=DATE,
        caption="Название",
        filename="book.epub",
        mime_type="epub",
        size_bytes=1024,
        sha256="a" * 64,
        s3_key=f"books/{'a' * 64}.epub",
        ingested_at=DATE,
    )


class _FakeSender:
    """Фейк отправителя: падает первые ``fail_times`` вызовов."""

    def __init__(self, fail_times: int = 0):
        self.fail_times = fail_times
        self.calls = 0
        self.sent: list[tuple[str, bytes]] = []

    async def send(self, routing_key: str, body: bytes) -> None:
        self.calls += 1
        if self.calls <= self.fail_times:
            raise RuntimeError("broker down")
        self.sent.append((routing_key, body))


def _sleeper(log: list):
    async def sleep(seconds):
        log.append(seconds)

    return sleep


def test_event_to_json_contract() -> None:
    """Событие сериализуется в JSON с версией контракта и ISO-датами."""
    payload = json.loads(_event().to_json())

    assert payload["event_version"] == 1
    assert payload["dialog_id"] == 42
    assert payload["dialog_type"] == "channel"
    assert payload["message_date"] == DATE.isoformat()
    assert payload["s3_key"].endswith(".epub")


@pytest.mark.asyncio
async def test_publish_sends_event_to_routing_key() -> None:
    """Успешная публикация отправляет событие с верным routing key."""
    sender = _FakeSender()

    await BookPublisher(sender).publish(_event())

    assert sender.calls == 1
    routing_key, body = sender.sent[0]
    assert routing_key == ROUTING_KEY
    assert json.loads(body)["sha256"] == "a" * 64


@pytest.mark.asyncio
async def test_publish_retries_then_succeeds() -> None:
    """После сбоев публикатор повторяет с backoff и в итоге отправляет."""
    sender = _FakeSender(fail_times=2)
    slept: list = []

    await BookPublisher(sender, sleep=_sleeper(slept)).publish(_event())

    assert sender.calls == 3
    assert len(sender.sent) == 1
    assert len(slept) == 2  # backoff после двух неудач


@pytest.mark.asyncio
async def test_publish_stops_after_max_attempts() -> None:
    """После 10 неудачных попыток бросается PublishError (остановка сервиса)."""
    sender = _FakeSender(fail_times=999)
    slept: list = []

    with pytest.raises(PublishError):
        await BookPublisher(sender, sleep=_sleeper(slept)).publish(_event())

    assert sender.calls == 10
    assert sender.sent == []
    assert len(slept) == 9  # backoff между попытками, но не после последней


# --- AioPikaSender: внедрение контекста трассировки -------------------------


class _FakeExchange:
    """Фейк exchange: собирает опубликованные сообщения."""

    def __init__(self):
        self.published: list = []

    async def publish(self, message, routing_key, **kwargs):
        self.published.append((message, routing_key))


class _FakeChannel:
    """Фейк канала: confirm_delivery и declare_exchange."""

    def __init__(self):
        self.exchange = _FakeExchange()

    async def confirm_delivery(self):
        pass

    async def declare_exchange(self, name, type, durable=True, **kwargs):
        return self.exchange


@pytest.mark.asyncio
async def test_aio_pika_sender_injects_traceparent() -> None:
    """AioPikaSender.send внедряет traceparent в заголовки сообщения."""
    channel = _FakeChannel()
    sender = AioPikaSender(channel)
    tracer = TracerProvider().get_tracer("test")

    with tracer.start_as_current_span("root"):
        await sender.send(ROUTING_KEY, b"{}")

    message, routing_key = channel.exchange.published[0]
    assert routing_key == ROUTING_KEY
    assert "traceparent" in message.headers


@pytest.mark.asyncio
async def test_aio_pika_sender_without_span_has_no_traceparent() -> None:
    """Без активного спана заголовки не содержат traceparent (best-effort)."""
    channel = _FakeChannel()
    sender = AioPikaSender(channel)

    await sender.send(ROUTING_KEY, b"{}")

    message, _ = channel.exchange.published[0]
    assert not message.headers or "traceparent" not in message.headers