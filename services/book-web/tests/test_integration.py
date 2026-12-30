"""Сквозной интеграционный тест book-web на реальных OpenSearch/S3/book-metadata/book-cards.

Выполняется только при заданных переменных окружения; иначе пропускается.
Тест использует уникальный ``sha256`` и убирает за собой созданные данные во
всех четырёх источниках (OpenSearch, PostgreSQL book-metadata, book-cards, S3).

Сквозной поток: подготовка данных книги → запросы к API book-web (поиск,
авторы, издательства, карточка, первая страница PDF) → сверка ответов.
"""

import hashlib
import os
import uuid
from datetime import datetime, timezone

import boto3
import httpx
import pytest
from opensearchpy import OpenSearch
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from book_web.api import create_app
from book_web.cards_client import BookCardsClient
from book_web.db import BookMetadataDB, create_sessionmaker
from book_web.first_page import FirstPageRenderer
from book_web.search import BookSearch

_REQUIRED_ENV = (
    "OPENSEARCH_URL",
    "OPENSEARCH_USER",
    "OPENSEARCH_PASSWORD",
    "BOOK_METADATA_DATABASE_URL",
    "BOOK_CARDS_URL",
    "S3_ENDPOINT_URL",
    "S3_BUCKET",
    "S3_ACCESS_KEY",
    "S3_SECRET_KEY",
)

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        not all(os.environ.get(name) for name in _REQUIRED_ENV),
        reason="Интеграционный тест требует переменные окружения: " + ", ".join(_REQUIRED_ENV),
    ),
]

_TITLE = "Integration Test Book"
_AUTHOR = "Test Author"
_PUBLISHER = "Test Publisher"
_ISBN = "9780000000001"
_YEAR = "2020"


def _make_pdf() -> bytes:
    """Минимальный PDF с одной страницей (для рендера первой страницы)."""
    import pymupdf as fitz

    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Integration test page")
    pdf = doc.tobytes()
    doc.close()
    return pdf


async def _always_ok() -> bool:
    return True


async def test_end_to_end_search_card_and_first_page() -> None:
    """Поиск, авторы, издательства, карточка и первая страница PDF на реальных сервисах."""
    sha256 = hashlib.sha256(str(uuid.uuid4()).encode()).hexdigest()
    s3_key = f"books/{sha256}.pdf"
    pdf = _make_pdf()
    index = os.environ.get("OPENSEARCH_INDEX", "homelib")
    bucket = os.environ["S3_BUCKET"]

    os_client = OpenSearch(
        hosts=[os.environ["OPENSEARCH_URL"]],
        http_auth=(os.environ["OPENSEARCH_USER"], os.environ["OPENSEARCH_PASSWORD"]),
        verify_certs=False,
    )
    search = BookSearch(os_client, index)
    s3 = boto3.client(
        "s3",
        endpoint_url=os.environ["S3_ENDPOINT_URL"],
        aws_access_key_id=os.environ["S3_ACCESS_KEY"],
        aws_secret_access_key=os.environ["S3_SECRET_KEY"],
    )
    md_url = os.environ["BOOK_METADATA_DATABASE_URL"]
    md_engine = create_async_engine(md_url)
    metadata_db = BookMetadataDB(create_sessionmaker(md_url))
    cards_client = BookCardsClient(os.environ["BOOK_CARDS_URL"])
    first_page = FirstPageRenderer(s3, bucket)

    try:
        # --- Подготовка данных в 4 источниках ---
        s3.put_object(Bucket=bucket, Key=s3_key, Body=pdf, ContentType="application/pdf")

        now = datetime.now(timezone.utc)
        async with md_engine.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO book_metadata "
                    "(sha256, isbn, title, authors, publisher, year, description, fetched_at, created_at) "
                    "VALUES (:sha256, :isbn, :title, CAST(:authors AS json), :publisher, :year, :description, :now, :now)"
                ),
                {
                    "sha256": sha256,
                    "isbn": _ISBN,
                    "title": _TITLE,
                    "authors": f'["{_AUTHOR}"]',
                    "publisher": _PUBLISHER,
                    "year": _YEAR,
                    "description": "Тестовое описание",
                    "now": now,
                },
            )

        async with httpx.AsyncClient(base_url=os.environ["BOOK_CARDS_URL"], timeout=10.0) as hc:
            resp = await hc.post(
                "/v1/books",
                json={"sha256": sha256, "s3_key": s3_key, "size_bytes": len(pdf), "mime_type": "application/pdf", "description": "Тест"},
            )
            assert resp.status_code in (200, 201), resp.text

        os_client.index(
            index=index,
            id=sha256,
            body={"sha256": sha256, "title": _TITLE, "authors": [_AUTHOR], "isbn": _ISBN, "publisher": _PUBLISHER, "year": _YEAR, "markdown_s3_key": s3_key},
        )
        os_client.indices.refresh(index=index)

        # --- Запросы к API book-web ---
        app = create_app(search, metadata_db, cards_client, first_page, {"opensearch": _always_ok, "s3": _always_ok})
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as ac:
            r = await ac.get("/api/books", params={"q": "Integration Test Book"})
            assert r.status_code == 200
            assert any(b["sha256"] == sha256 for b in r.json()), "книга не найдена в поиске"

            r = await ac.get("/api/authors", params={"q": "Test Author"})
            assert r.status_code == 200 and "Test Author" in r.json()

            r = await ac.get("/api/publishers", params={"q": "Test Publisher"})
            assert r.status_code == 200 and "Test Publisher" in r.json()

            r = await ac.get(f"/api/books/{sha256}")
            assert r.status_code == 200
            assert r.json()["title"] == _TITLE

            r = await ac.get(f"/api/books/{sha256}/first-page")
            assert r.status_code == 200
            assert r.headers["content-type"] == "image/png"
            assert r.content.startswith(b"\x89PNG"), "первая страница не PNG"
    finally:
        # --- Уборка во всех источниках ---
        try:
            os_client.delete(index=index, id=sha256, ignore=404)
        except Exception:  # noqa: BLE001
            pass
        try:
            async with md_engine.begin() as conn:
                await conn.execute(text("DELETE FROM book_metadata WHERE sha256 = :sha256"), {"sha256": sha256})
        except Exception:  # noqa: BLE001
            pass
        try:
            async with httpx.AsyncClient(base_url=os.environ["BOOK_CARDS_URL"], timeout=10.0) as hc:
                await hc.delete(f"/v1/books/{sha256}")
        except Exception:  # noqa: BLE001
            pass
        try:
            s3.delete_object(Bucket=bucket, Key=s3_key)
        except Exception:  # noqa: BLE001
            pass
        await cards_client.aclose()
        os_client.close()
        await md_engine.dispose()
