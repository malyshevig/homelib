"""Сквозной интеграционный тест book-metadata на реальных RabbitMQ/S3/PostgreSQL.

Тест выполняется только при заданных переменных окружения (``RABBITMQ_URL``,
``S3_*``, ``DATABASE_URL``); иначе пропускается — юнит-тесты не должны зависеть
от внешней инфраструктуры.

Для изоляции тест использует собственные exchange и очереди с уникальным
суффиксом, не вмешивается в рабочие очереди сервиса и убирает за собой созданное
(объект S3, запись в БД, очереди, exchange).

Сквозной поток:
1. Генерация Markdown с ISBN и загрузка в S3.
2. Публикация события ``book.converted``.
3. Реальные компоненты сервиса (``declare_topology``, ``process_with_retry``,
   ``handle_converted_event``, ``process_event``, ``MarkdownStorage``,
   ``MetaReadyPublisher``, слой БД, isbnlib, REST-клиент метаданных) потребляют
   событие, скачивают Markdown, извлекают ISBN, получают метаданные через
   REST-сервис, сохраняют их в PostgreSQL и публикуют ``book.meta_ready``.
4. Сверка: в ``book_metadata`` появилась запись с ISBN и метаданными; событие
   ``book.meta_ready`` перехвачено и соответствует контракту.
"""

import asyncio
import hashlib
import json
import os
import uuid

import aio_pika
import boto3
import pytest
from sqlalchemy import delete, select

from book_metadata import db
from book_metadata.main import handle_converted_event
from book_metadata.metadata_client import MetadataClient
from book_metadata.models import BookMetadata
from book_metadata.rabbitmq import (
    CONVERTED_ROUTING_KEY,
    META_READY_ROUTING_KEY,
    MetaReadyPublisher,
    declare_topology,
    process_with_retry,
)
from book_metadata.storage import MarkdownStorage

_REQUIRED_ENV = (
    "RABBITMQ_URL",
    "S3_ENDPOINT_URL",
    "S3_BUCKET",
    "S3_ACCESS_KEY",
    "S3_SECRET_KEY",
    "DATABASE_URL",
    "METADATA_SERVICE_URL",
)

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        not all(os.environ.get(name) for name in _REQUIRED_ENV),
        reason="Интеграционный тест требует переменные окружения "
        "RABBITMQ_URL, S3_ENDPOINT_URL, S3_BUCKET, S3_ACCESS_KEY, S3_SECRET_KEY, "
        "DATABASE_URL, METADATA_SERVICE_URL",
    ),
]

# ISBN, точно возвращаемый Open Library (проверено сетевым вызовом)
_TEST_ISBN = "9780306406157"
_MARKDOWN = f"# Тестовая книга\n\nISBN: {_TEST_ISBN}\n"


async def _wait_for_record(sessionmaker, sha256: str, timeout: float):
    """Опрашивает БД до появления записи с заданным sha256; иначе ``None``."""
    loop = asyncio.get_event_loop()
    deadline = loop.time() + timeout
    while loop.time() < deadline:
        async with sessionmaker() as session:
            result = await session.execute(
                select(BookMetadata).where(BookMetadata.sha256 == sha256)
            )
            record = result.scalar_one_or_none()
            if record is not None:
                return record
        await asyncio.sleep(0.5)
    return None


async def test_end_to_end_converted_to_metadata() -> None:
    """book.converted → запись в book_metadata + событие book.meta_ready."""
    rabbitmq_url = os.environ["RABBITMQ_URL"]
    bucket = os.environ["S3_BUCKET"]
    database_url = os.environ["DATABASE_URL"]
    exchange_name = f"homelib.ingest.itest-{uuid.uuid4().hex[:8]}"

    # Уникальный sha256 на каждый прогон — не задеваем идемпотентность прошлых
    sha256 = hashlib.sha256(f"{_MARKDOWN}{uuid.uuid4()}".encode()).hexdigest()
    markdown_key = f"markdown/{sha256}.md"

    s3 = boto3.client(
        "s3",
        endpoint_url=os.environ["S3_ENDPOINT_URL"],
        aws_access_key_id=os.environ["S3_ACCESS_KEY"],
        aws_secret_access_key=os.environ["S3_SECRET_KEY"],
    )
    s3.put_object(Bucket=bucket, Key=markdown_key, Body=_MARKDOWN.encode("utf-8"))

    engine = db.create_engine(database_url)
    sessionmaker = db.create_sessionmaker(engine)
    storage = MarkdownStorage(s3, bucket)
    metadata_client = MetadataClient(os.environ["METADATA_SERVICE_URL"])

    connection = None
    channel = None
    queue_name = dlq_name = dlx_name = None
    try:
        connection = await aio_pika.connect_robust(rabbitmq_url)
        channel = await connection.channel()
        suffix = uuid.uuid4().hex[:8]
        queue_name = f"book-metadata.itest-{suffix}"
        dlq_name = f"{queue_name}.dlq"
        dlx_name = f"{queue_name}.dlx"

        exchange = await channel.declare_exchange(
            exchange_name, aio_pika.ExchangeType.TOPIC, durable=True
        )

        # Очередь-перехватчик для события book.meta_ready
        capture = await channel.declare_queue(exclusive=True)
        await capture.bind(exchange, routing_key=META_READY_ROUTING_KEY)
        meta_ready: asyncio.Queue = asyncio.Queue()

        async def on_meta_ready(message) -> None:
            await meta_ready.put(message)

        await capture.consume(on_meta_ready, no_ack=True)

        work_queue = await declare_topology(
            channel,
            exchange_name,
            queue_name=queue_name,
            dlq_name=dlq_name,
            dlx_name=dlx_name,
        )
        await channel.set_qos(prefetch_count=1)

        publisher = MetaReadyPublisher(channel, exchange_name)

        async def handler(body: bytes) -> None:
            await handle_converted_event(
                body,
                sessionmaker=sessionmaker,
                storage=storage,
                publisher=publisher,
                metadata_client=metadata_client,
                max_attempts=3,
            )

        async def on_message(message) -> None:
            await process_with_retry(message, handler, max_attempts=3)

        await work_queue.consume(on_message)

        # Публикация book.converted (контракт book-converter)
        event_json = json.dumps(
            {
                "event_version": 1,
                "sha256": sha256,
                "s3_key": f"books/{sha256}.epub",
                "markdown_s3_key": markdown_key,
                "format": "epub",
                "converted_at": "2026-12-27T00:00:00+00:00",
            }
        )
        await exchange.publish(
            aio_pika.Message(event_json.encode("utf-8"), content_type="application/json"),
            routing_key=CONVERTED_ROUTING_KEY,
        )

        # Ожидание записи в БД (сетевой вызов REST-сервиса + повторы)
        record = await _wait_for_record(sessionmaker, sha256, timeout=90)
        assert record is not None, "Запись не появилась в book_metadata за 90 секунд"

        # Сверка записи в БД
        assert record.sha256 == sha256
        assert record.isbn == _TEST_ISBN
        assert record.markdown_key == markdown_key
        assert record.title, "Название пусто"
        assert record.authors, "Авторы пусты"
        assert record.source in ("isbnlib", "llm")

        # Перехват и сверка события book.meta_ready
        try:
            meta_msg = await asyncio.wait_for(meta_ready.get(), timeout=30)
        except asyncio.TimeoutError:
            pytest.fail("Событие book.meta_ready не пришло за 30 секунд")
        payload = json.loads(meta_msg.body)
        assert payload["event_version"] == 1
        assert payload["sha256"] == sha256
        assert payload["isbn"] == _TEST_ISBN
        assert payload["markdown_s3_key"] == markdown_key
        assert payload["title"], "Название пусто в событии"
        assert payload["authors"], "Авторы пусты в событии"
        assert payload["source"] in ("isbnlib", "llm")
        assert payload["enriched_at"], "Время обогащения пусто в событии"
    finally:
        # Уборка: запись в БД, объект S3, очереди, exchange и соединение
        try:
            async with sessionmaker() as session:
                await session.execute(
                    delete(BookMetadata).where(BookMetadata.sha256 == sha256)
                )
                await session.commit()
        except Exception:  # noqa: BLE001 — уборка не должна ронять тест
            pass
        try:
            s3.delete_object(Bucket=bucket, Key=markdown_key)
        except Exception:  # noqa: BLE001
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
        await metadata_client.aclose()
        await engine.dispose()
