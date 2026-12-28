"""Сквозной интеграционный тест book-indexer на реальных RabbitMQ/S3/Qdrant/модели.

Тест выполняется только при заданных переменных окружения (``RABBITMQ_URL``,
``S3_*``, ``QDRANT_URL``, ``EMBEDDINGS_URL``); иначе пропускается — юнит-тесты
не должны зависеть от внешней инфраструктуры.

Для изоляции тест использует собственные exchange и очереди с уникальным
суффиксом, не вмешивается в рабочие очереди сервиса и убирает за собой
созданное (объект S3, точки в Qdrant, очереди, exchange).

Сквозной поток:
1. Генерация Markdown и загрузка в S3.
2. Публикация события ``book.converted``.
3. Реальные компоненты сервиса (``declare_topology``, ``process_with_retry``,
   ``handle_converted_event``, ``process_event``, ``MarkdownStorage``,
   ``EmbeddingsClient``, ``QdrantStore``) потребляют событие, скачивают
   Markdown, режут на чанки, получают эмбеддинги у модели и пишут точки
   в коллекцию Qdrant.
4. Сверка: в коллекции появились точки с ``sha256`` и payload чанков;
   повтор события не создаёт дубликатов (старые чанки заменены новыми).
"""

import asyncio
import hashlib
import json
import os
import uuid

import aio_pika
import boto3
import pytest
from qdrant_client import AsyncQdrantClient
from qdrant_client.models import FieldCondition, Filter, MatchValue

from book_indexer.chunking import split_into_chunks
from book_indexer.embeddings import EmbeddingsClient
from book_indexer.main import handle_converted_event
from book_indexer.qdrant_store import QdrantStore
from book_indexer.rabbitmq import (
    CONVERTED_ROUTING_KEY,
    declare_topology,
    process_with_retry,
)
from book_indexer.storage import MarkdownStorage

_REQUIRED_ENV = (
    "RABBITMQ_URL",
    "S3_ENDPOINT_URL",
    "S3_BUCKET",
    "S3_ACCESS_KEY",
    "S3_SECRET_KEY",
    "QDRANT_URL",
    "EMBEDDINGS_URL",
)

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        not all(os.environ.get(name) for name in _REQUIRED_ENV),
        reason="Интеграционный тест требует переменные окружения: "
        + ", ".join(_REQUIRED_ENV),
    ),
]

# Параметры чанкинга теста: текст гарантированно даёт несколько чанков
_CHUNK_SIZE = 500
_CHUNK_OVERLAP = 50
_MARKDOWN = "\n\n".join(
    f"Абзац номер {i}. " + "слово " * 60 for i in range(12)
)


def _sha256_filter(sha256: str) -> Filter:
    """Фильтр Qdrant по полю payload ``sha256``."""
    return Filter(must=[FieldCondition(key="sha256", match=MatchValue(value=sha256))])


async def _count_points(client, collection: str, sha256: str) -> int:
    """Число точек книги с заданным sha256 в коллекции."""
    result = await client.count(
        collection, count_filter=_sha256_filter(sha256), exact=True
    )
    return result.count


async def _scroll_points(client, collection: str, sha256: str, limit: int):
    """Точки книги с заданным sha256 (до ``limit`` штук)."""
    points, _ = await client.scroll(
        collection, limit=limit, scroll_filter=_sha256_filter(sha256)
    )
    return points


async def _wait_for_points(client, collection: str, sha256: str, expected: int, timeout: float):
    """Опрашивает Qdrant, пока число точек не станет равным ``expected``."""
    loop = asyncio.get_event_loop()
    deadline = loop.time() + timeout
    while loop.time() < deadline:
        if await _count_points(client, collection, sha256) == expected:
            return True
        await asyncio.sleep(0.5)
    return False


async def _wait_for_replacement(
    client, collection: str, sha256: str, expected: int, old_ids: set, timeout: float
):
    """Ждёт повторной обработки: точки заменены (новые id), число то же."""
    loop = asyncio.get_event_loop()
    deadline = loop.time() + timeout
    while loop.time() < deadline:
        points = await _scroll_points(client, collection, sha256, expected + 10)
        ids = {point.id for point in points}
        if len(points) == expected and not (ids & old_ids):
            return True
        await asyncio.sleep(0.5)
    return False


async def test_end_to_end_converted_to_qdrant() -> None:
    """book.converted → чанки в коллекции Qdrant со ссылкой sha256."""
    rabbitmq_url = os.environ["RABBITMQ_URL"]
    bucket = os.environ["S3_BUCKET"]
    collection = os.environ.get("QDRANT_COLLECTION", "homelib")

    # Уникальный sha256 на каждый прогон — не задеваем данные прошлых прогонов
    sha256 = hashlib.sha256(f"{_MARKDOWN}{uuid.uuid4()}".encode()).hexdigest()
    markdown_key = f"markdown/{sha256}.md"
    expected_chunks = len(
        split_into_chunks(_MARKDOWN, _CHUNK_SIZE, _CHUNK_OVERLAP)
    )
    assert expected_chunks > 1, "Тест должен давать несколько чанков"

    s3 = boto3.client(
        "s3",
        endpoint_url=os.environ["S3_ENDPOINT_URL"],
        aws_access_key_id=os.environ["S3_ACCESS_KEY"],
        aws_secret_access_key=os.environ["S3_SECRET_KEY"],
    )
    s3.put_object(Bucket=bucket, Key=markdown_key, Body=_MARKDOWN.encode("utf-8"))

    qdrant_client = AsyncQdrantClient(url=os.environ["QDRANT_URL"])
    store = QdrantStore(qdrant_client, collection)
    await store.ensure_collection()
    embeddings = EmbeddingsClient(
        os.environ["EMBEDDINGS_URL"], "BAAI/bge-m3", batch_size=8
    )
    storage = MarkdownStorage(s3, bucket)

    connection = None
    channel = None
    exchange_name = queue_name = dlq_name = dlx_name = None
    try:
        connection = await aio_pika.connect_robust(rabbitmq_url)
        channel = await connection.channel()
        suffix = uuid.uuid4().hex[:8]
        exchange_name = f"homelib.ingest.itest-{suffix}"
        queue_name = f"book-indexer.itest-{suffix}"
        dlq_name = f"{queue_name}.dlq"
        dlx_name = f"{queue_name}.dlx"

        exchange = await channel.declare_exchange(
            exchange_name, aio_pika.ExchangeType.TOPIC, durable=True
        )
        work_queue = await declare_topology(
            channel,
            exchange_name,
            queue_name=queue_name,
            dlq_name=dlq_name,
            dlx_name=dlx_name,
        )
        await channel.set_qos(prefetch_count=1)

        async def handler(body: bytes) -> None:
            await handle_converted_event(
                body,
                storage=storage,
                embeddings=embeddings,
                store=store,
                chunk_size=_CHUNK_SIZE,
                chunk_overlap=_CHUNK_OVERLAP,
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
                "converted_at": "2026-12-28T00:00:00+00:00",
            }
        )
        await exchange.publish(
            aio_pika.Message(
                event_json.encode("utf-8"), content_type="application/json"
            ),
            routing_key=CONVERTED_ROUTING_KEY,
        )

        # Ожидание записи чанков (скачивание + модель + Qdrant)
        assert await _wait_for_points(
            qdrant_client, collection, sha256, expected_chunks, timeout=120
        ), f"Чанки не появились в коллекции {collection!r} за 120 секунд"

        # Сверка payload точек
        points = await _scroll_points(
            qdrant_client, collection, sha256, expected_chunks
        )
        assert len(points) == expected_chunks
        assert sorted(point.payload["chunk_index"] for point in points) == list(
            range(expected_chunks)
        )
        assert all(point.payload["markdown_s3_key"] == markdown_key for point in points)
        assert all(point.payload["text"] for point in points)
        old_ids = {point.id for point in points}

        # Идемпотентность: повтор события заменяет чанки, дубликатов нет
        await exchange.publish(
            aio_pika.Message(
                event_json.encode("utf-8"), content_type="application/json"
            ),
            routing_key=CONVERTED_ROUTING_KEY,
        )
        assert await _wait_for_replacement(
            qdrant_client, collection, sha256, expected_chunks, old_ids, timeout=60
        ), "Повторное событие не заменило чанки за 60 секунд"
        assert await _count_points(qdrant_client, collection, sha256) == expected_chunks
    finally:
        # Уборка: точки в Qdrant, объект S3, очереди, exchange, соединения
        try:
            await store.delete_by_sha256(sha256)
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
                if exchange_name:
                    await channel.exchange_delete(exchange_name)
            except Exception:  # noqa: BLE001
                pass
        if connection is not None:
            try:
                await connection.close()
            except Exception:  # noqa: BLE001
                pass
        await embeddings.aclose()
        await qdrant_client.close()
