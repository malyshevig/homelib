"""Сквозной интеграционный тест book-converter на реальных RabbitMQ и S3 (MinIO).

Тест выполняется только при заданных переменных окружения (``RABBITMQ_URL``,
``S3_ENDPOINT_URL``, ``S3_BUCKET``, ``S3_ACCESS_KEY``, ``S3_SECRET_KEY``) и
доступном pandoc; иначе пропускается — юнит-тесты не должны зависеть от
внешней инфраструктуры.

Для изоляции тест использует собственные exchange и очереди с уникальным
суффиксом, поэтому не вмешивается в рабочие очереди сервиса и убирает за собой
созданное (объекты S3, очереди, exchange).

Сквозной поток:
1. Генерация тестового EPUB через pandoc и загрузка в S3 по ключу
   ``books/<sha256>.epub``.
2. Публикация события ``book.ingested`` (контракт telegram-book-ingest).
3. Реальные компоненты сервиса (``declare_topology``, ``process_with_retry``,
   ``convert_event``, ``BookStorage``, ``BookEventPublisher``) потребляют
   событие, скачивают книгу, конвертируют её в Markdown через pandoc и
   загружают в S3.
4. Сверка: событие ``book.converted`` перехвачено, Markdown-объект появился в S3
   по ключу ``markdown/<sha256>.md`` и содержит текст книги.
5. Идемпотентность: повторное событие не приводит к повторной конвертации и
   повторной публикации ``book.converted``.

Событие ``book.converted`` перехватывается консьюмером очереди-перехватчика
(``Queue.get`` не подходит: это «выбрать сообщение, если есть», а не ожидание).
"""

import asyncio
import hashlib
import json
import os
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path

import aio_pika
import boto3
import pytest

from book_converter.events import BookIngestedEvent
from book_converter.pipeline import convert_event
from book_converter.rabbitmq import (
    CONVERTED_ROUTING_KEY,
    INGESTED_ROUTING_KEY,
    BookEventPublisher,
    declare_topology,
    process_with_retry,
)
from book_converter.storage import BookStorage

try:
    import pypandoc

    _HAS_PYPANDOC = True
except ImportError:  # pandoc не установлен — интеграционный тест не нужен
    _HAS_PYPANDOC = False

# Переменные окружения тестового стенда (те же, что и у сервиса)
_REQUIRED_ENV = (
    "RABBITMQ_URL",
    "S3_ENDPOINT_URL",
    "S3_BUCKET",
    "S3_ACCESS_KEY",
    "S3_SECRET_KEY",
)

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        not _HAS_PYPANDOC
        or not all(os.environ.get(name) for name in _REQUIRED_ENV),
        reason="Интеграционный тест требует pandoc и переменные окружения "
        "RABBITMQ_URL, S3_ENDPOINT_URL, S3_BUCKET, S3_ACCESS_KEY, S3_SECRET_KEY",
    ),
]

# Текст тестовой книги: по нему сверяем содержимое Markdown в S3
_BOOK_TITLE = "Тестовая книга интеграции"
_BOOK_TEXT = "Тело первой главы."


async def _wait_until(predicate, timeout: float, interval: float = 0.1) -> bool:
    """Опрашивает ``predicate`` до истечения ``timeout``; истина — успех."""
    loop = asyncio.get_event_loop()
    deadline = loop.time() + timeout
    while loop.time() < deadline:
        if predicate():
            return True
        await asyncio.sleep(interval)
    return predicate()


def _ingested_event_json(
    sha256: str, s3_key: str, filename: str, mime_type: str, size_bytes: int
) -> str:
    """Собирает событие ``book.ingested`` по контракту telegram-book-ingest."""
    now = datetime.now(timezone.utc).isoformat()
    return json.dumps(
        {
            "event_version": 1,
            "dialog_id": 1,
            "dialog_title": "Интеграционный тест",
            "dialog_type": "private",
            "message_id": 1,
            "message_date": now,
            "caption": None,
            "filename": filename,
            "mime_type": mime_type,
            "size_bytes": size_bytes,
            "sha256": sha256,
            "s3_key": s3_key,
            "ingested_at": now,
        },
        ensure_ascii=False,
    )


async def test_end_to_end_ingest_to_converted() -> None:
    """book.ingested → Markdown в S3 → book.converted; повтор идемпотентен."""
    rabbitmq_url = os.environ["RABBITMQ_URL"]
    bucket = os.environ["S3_BUCKET"]
    # Уникальные имена: тест не пересекается с рабочими очередями сервиса
    exchange_name = f"homelib.ingest.itest-{uuid.uuid4().hex[:8]}"

    # 1. Тестовый EPUB через pandoc и его загрузка в S3
    with tempfile.TemporaryDirectory() as tmpdir:
        epub_path = Path(tmpdir) / "itest.epub"
        pypandoc.convert_text(
            f"# {_BOOK_TITLE}\n\n{_BOOK_TEXT}\n",
            "epub",
            format="markdown",
            outputfile=str(epub_path),
        )
        epub_bytes = epub_path.read_bytes()
    sha256 = hashlib.sha256(epub_bytes).hexdigest()
    book_key = f"books/{sha256}.epub"
    markdown_key = f"markdown/{sha256}.md"

    s3 = boto3.client(
        "s3",
        endpoint_url=os.environ["S3_ENDPOINT_URL"],
        aws_access_key_id=os.environ["S3_ACCESS_KEY"],
        aws_secret_access_key=os.environ["S3_SECRET_KEY"],
    )
    s3.put_object(Bucket=bucket, Key=book_key, Body=epub_bytes)

    connection = None
    channel = None
    queue_name = dlq_name = dlx_name = None
    try:
        connection = await aio_pika.connect_robust(rabbitmq_url)
        channel = await connection.channel()
        suffix = uuid.uuid4().hex[:8]
        queue_name = f"book-converter.itest-{suffix}"
        dlq_name = f"{queue_name}.dlq"
        dlx_name = f"{queue_name}.dlx"

        # Exchange и очередь-перехватчик для book.converted
        exchange = await channel.declare_exchange(
            exchange_name, aio_pika.ExchangeType.TOPIC, durable=True
        )
        capture = await channel.declare_queue(exclusive=True)
        await capture.bind(exchange, routing_key=CONVERTED_ROUTING_KEY)

        # Реальная топология сервиса с уникальными именами
        work_queue = await declare_topology(
            channel,
            exchange_name,
            queue_name=queue_name,
            dlq_name=dlq_name,
            dlx_name=dlx_name,
        )
        await channel.set_qos(prefetch_count=1)

        storage = BookStorage(s3, bucket)
        publisher = BookEventPublisher(channel, exchange_name)
        processed: list[str] = []
        captured: asyncio.Queue = asyncio.Queue()

        async def handler(body: bytes) -> None:
            event = BookIngestedEvent.from_json(body)
            await convert_event(event, storage, publisher)

        async def on_message(message) -> None:
            processed.append(await process_with_retry(message, handler, max_attempts=3))

        async def on_converted(message) -> None:
            # Очередь перехвата — тестовый артефакт: no_ack, только фиксация
            await captured.put(message)

        await work_queue.consume(on_message)
        await capture.consume(on_converted, no_ack=True)

        # 2. Публикация book.ingested (реальный контракт продюсера)
        event_json = _ingested_event_json(
            sha256, book_key, "itest.epub", "application/epub+zip", len(epub_bytes)
        )
        await exchange.publish(
            aio_pika.Message(event_json.encode("utf-8"), content_type="application/json"),
            routing_key=INGESTED_ROUTING_KEY,
        )

        # 3. Ожидание события book.converted (консьюмер, а не Queue.get)
        try:
            converted = await asyncio.wait_for(captured.get(), timeout=60)
        except asyncio.TimeoutError:
            pytest.fail("Событие book.converted не пришло за 60 секунд")
        payload = json.loads(converted.body)

        # 4. Сверка события конвертации и объектов S3
        assert payload["event_version"] == 1
        assert payload["sha256"] == sha256
        assert payload["s3_key"] == book_key
        assert payload["markdown_s3_key"] == markdown_key
        assert payload["format"] == "epub"

        head = s3.head_object(Bucket=bucket, Key=markdown_key)
        assert head["ContentLength"] > 0, "Markdown-объект пуст"
        markdown_body = s3.get_object(Bucket=bucket, Key=markdown_key)["Body"].read()
        assert _BOOK_TITLE.encode("utf-8") in markdown_body, (
            "Markdown не содержит текст книги"
        )

        # 5. Идемпотентность: повторное событие не конвертирует и не публикует
        processed.clear()
        await exchange.publish(
            aio_pika.Message(event_json.encode("utf-8"), content_type="application/json"),
            routing_key=INGESTED_ROUTING_KEY,
        )
        assert await _wait_until(lambda: len(processed) == 1, timeout=30), (
            "Повторное событие не было обработано"
        )
        with pytest.raises(asyncio.TimeoutError):
            await asyncio.wait_for(captured.get(), timeout=3)
    finally:
        # Уборка: объекты S3, очереди, exchange и соединение
        for key in (book_key, markdown_key):
            try:
                s3.delete_object(Bucket=bucket, Key=key)
            except Exception:  # noqa: BLE001 — уборка не должна ронять тест
                pass
        if channel is not None:
            try:
                if queue_name:
                    await channel.queue_delete(queue_name, if_unused=False, if_empty=False)
                if dlq_name:
                    await channel.queue_delete(dlq_name, if_unused=False, if_empty=False)
                if dlx_name:
                    await channel.exchange_delete(dlx_name)
                await channel.exchange_delete(exchange_name)
            except Exception:  # noqa: BLE001
                pass
        if connection is not None:
            try:
                await connection.close()
            except Exception:  # noqa: BLE001
                pass
