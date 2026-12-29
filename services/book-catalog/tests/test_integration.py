"""Сквозной интеграционный тест book-catalog на реальных RabbitMQ/OpenSearch.

Тест выполняется только при заданных переменных окружения (``RABBITMQ_URL``,
``OPENSEARCH_URL``, ``OPENSEARCH_USER``, ``OPENSEARCH_PASSWORD``); иначе
пропускается — юнит-тесты не должны зависеть от внешней инфраструктуры.

Для изоляции тест использует собственные exchange и очереди с уникальным
суффиксом и уникальный ``sha256`` книги; уборка — точка по ``sha256``, очереди
и exchange. Индекс каталога не удаляется (он общий и создаётся сервисом).

Сквозной поток:
1. Публикация события ``book.meta_ready`` в тестовый exchange.
2. Реальные компоненты сервиса (``declare_topology``, ``process_with_retry``,
   ``handle_meta_ready_event``, ``process_event``, ``OpenSearchStore``)
   потребляют событие и индексируют документ в OpenSearch.
3. Сверка: документ доступен по ``sha256``; ``POST /search`` находит книгу по
   названию, автору, ISBN, издательству и году.
"""

import asyncio
import hashlib
import json
import os
import uuid

import aio_pika
import httpx
import pytest
from opensearchpy import NotFoundError, OpenSearch

from book_catalog.api import create_app
from book_catalog.main import handle_meta_ready_event
from book_catalog.opensearch_store import OpenSearchStore
from book_catalog.rabbitmq import (
    META_READY_ROUTING_KEY,
    declare_topology,
    process_with_retry,
)

_REQUIRED_ENV = (
    "RABBITMQ_URL",
    "OPENSEARCH_URL",
    "OPENSEARCH_USER",
    "OPENSEARCH_PASSWORD",
)

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        not all(os.environ.get(name) for name in _REQUIRED_ENV),
        reason="Интеграционный тест требует переменные окружения: "
        + ", ".join(_REQUIRED_ENV),
    ),
]

# Книга с различимыми полями для проверки поиска по каждому из них
_BOOK_FIELDS = {
    "isbn": "9780306406157",
    "title": "Dune",
    "authors": ["Frank Herbert"],
    "publisher": "Ace Books",
    "year": "1965",
}


async def _wait_for_doc(client, index: str, sha256: str, timeout: float) -> bool:
    """Опрашивает OpenSearch до появления документа по ``sha256`` (realtime get)."""
    loop = asyncio.get_event_loop()
    deadline = loop.time() + timeout
    while loop.time() < deadline:
        try:
            await asyncio.to_thread(client.get, index=index, id=sha256)
            return True
        except NotFoundError:
            await asyncio.sleep(0.5)
    return False


async def test_end_to_end_meta_ready_to_search() -> None:
    """book.meta_ready → документ в индексе → POST /search по всем полям."""
    rabbitmq_url = os.environ["RABBITMQ_URL"]
    index = os.environ.get("OPENSEARCH_INDEX", "homelib")

    # Уникальный sha256 на каждый прогон — не задеваем данные прошлых прогонов
    sha256 = hashlib.sha256(str(uuid.uuid4()).encode()).hexdigest()
    markdown_key = f"markdown/{sha256}.md"
    book = {"sha256": sha256, **_BOOK_FIELDS, "markdown_s3_key": markdown_key}

    client = OpenSearch(
        hosts=[os.environ["OPENSEARCH_URL"]],
        http_auth=(os.environ["OPENSEARCH_USER"], os.environ["OPENSEARCH_PASSWORD"]),
        verify_certs=False,
    )
    store = OpenSearchStore(client, index)
    await store.ensure_index()

    connection = None
    channel = None
    exchange_name = queue_name = dlq_name = dlx_name = None
    try:
        connection = await aio_pika.connect_robust(rabbitmq_url)
        channel = await connection.channel()
        suffix = uuid.uuid4().hex[:8]
        exchange_name = f"homelib.ingest.itest-{suffix}"
        queue_name = f"book-catalog.itest-{suffix}"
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
            await handle_meta_ready_event(body, store=store)

        async def on_message(message) -> None:
            await process_with_retry(message, handler, max_attempts=3)

        await work_queue.consume(on_message)

        # Публикация book.meta_ready (контракт book-metadata)
        event = {
            "event_version": 1,
            **book,
            "source": "openl",
            "enriched_at": "2026-12-29T00:00:00+00:00",
        }
        await exchange.publish(
            aio_pika.Message(
                json.dumps(event).encode("utf-8"), content_type="application/json"
            ),
            routing_key=META_READY_ROUTING_KEY,
        )

        # Ожидание индексации (потребление + запись в OpenSearch)
        assert await _wait_for_doc(client, index, sha256, timeout=60), (
            f"Документ {sha256} не появился в индексе {index!r} за 60 секунд"
        )

        # Refresh — чтобы документ стал доступен через поиск
        await asyncio.to_thread(client.indices.refresh, index=index)

        # Сверка поиска через реальный стек API по каждому полю
        app = create_app(store, {"opensearch": store.ping, "rabbitmq": store.ping})
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as ac:
            for field, value in [
                ("title", "Dune"),
                ("author", "Herbert"),
                ("isbn", "9780306406157"),
                ("publisher", "Ace"),
                ("year", "1965"),
            ]:
                response = await ac.post("/search", json={field: value})
                assert response.status_code == 200, f"поиск по {field}: {response.text}"
                found = [item["sha256"] for item in response.json()]
                assert sha256 in found, f"книга не найдена при поиске по {field}={value!r}"

            # Сверка полей найденной книги
            response = await ac.post("/search", json={"isbn": "9780306406157"})
            item = next(i for i in response.json() if i["sha256"] == sha256)
            assert item["title"] == "Dune"
            assert item["authors"] == ["Frank Herbert"]
            assert item["publisher"] == "Ace Books"
            assert item["year"] == "1965"
            assert item["markdown_s3_key"] == markdown_key
    finally:
        # Уборка: точка по sha256, очереди, exchange, соединения
        try:
            await asyncio.to_thread(client.delete, index=index, id=sha256, ignore=404)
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
                if exchange_name:
                    await channel.exchange_delete(exchange_name)
            except Exception:  # noqa: BLE001
                pass
        if connection is not None:
            try:
                await connection.close()
            except Exception:  # noqa: BLE001
                pass
        await store.close()
