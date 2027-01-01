"""Разовая реиндексация каталога: все книги с карточками — в OpenSearch.

Индекс каталога (``homelib``) строится из событий ``book.meta_ready``, которые
book-metadata публикует только для книг с записью метаданных. Поэтому книги без
метаданных (обработанные до появления логики placeholder-карточек либо не
прошед конвертацию) в индексе отсутствуют, а у существующих документов нет
``filename``/``description``.

Скрипт читает все карточки (``book_cards``) и метаданные (``book_metadata``),
собирает документ каталога (в том же формате, что ``book_catalog.pipeline.
_build_document``) и индексирует его в OpenSearch:

* книга с метаданными — ``title``/``authors``/``isbn``/``publisher``/``year``/
  ``markdown_s3_key`` из записи метаданных, ``filename``/``description`` из
  карточки;
* книга без метаданных — ``title`` из caption/имени файла (как placeholder-
  карточка book-metadata), остальные поля ``null``, ``filename``/``description``
  из карточки.

``_id = sha256``, поэтому реиндексация идемпотентна: документ заменяется,
дубликаты не создаются. Повторный запуск безопасен.

Запуск (нужны ``asyncpg`` и ``opensearchpy`` — есть, например, в venv
book-web; URL к OpenSearch с хоста, не ``host.docker.internal``):

    OPENSEARCH_URL=https://localhost:9200 \
    OPENSEARCH_USER=... OPENSEARCH_PASSWORD=... OPENSEARCH_INDEX=homelib \
    BOOK_CARDS_DATABASE_URL=postgresql+asyncpg://user:pass@host:5432/book_cards \
    BOOK_METADATA_DATABASE_URL=postgresql+asyncpg://user:pass@host:5432/book_metadata \
    services/book-web/.venv/bin/python services/book-catalog/scripts/reindex.py
"""

import asyncio
import json
import os

import asyncpg
from opensearchpy import OpenSearch
from opensearchpy.helpers import bulk


def _dsn(url: str) -> str:
    """Приводит SQLAlchemy URL (postgresql+asyncpg://) к DSN для asyncpg."""
    return url.replace("postgresql+asyncpg://", "postgresql://")


def _parse_json(value):
    """Восстанавливает значение JSON-колонки из сырого asyncpg.

    asyncpg не десериализует ``json``/``jsonb`` сам и возвращает их строкой
    (``'["Автор"]'`` либо ``'null'``). Без разбора документ каталога получил бы
    ``authors`` строкой, а не массивом — в отличие от штатного конвейера
    (book-metadata → book-catalog), где SQLAlchemy десериализует JSON-колонку в
    list. Приводим к тому же виду: list / None.
    """
    if isinstance(value, str):
        return json.loads(value)
    return value


def _opensearch_client() -> OpenSearch:
    """Клиент OpenSearch по переменным окружения (те же, что у book-catalog)."""
    return OpenSearch(
        hosts=[os.environ["OPENSEARCH_URL"]],
        http_auth=(os.environ["OPENSEARCH_USER"], os.environ["OPENSEARCH_PASSWORD"]),
        verify_certs=os.environ.get("OPENSEARCH_VERIFY_CERTS", "false").lower() == "true",
    )


def _build_document(card: dict, meta: dict | None) -> dict:
    """Собирает документ каталога из карточки и (опционально) метаданных.

    Формат совпадает с ``book_catalog.pipeline._build_document``. Для книги без
    метаданных ``title`` берётся из caption/имени файла — как placeholder-
    карточка book-metadata.
    """
    if meta is not None:
        title = meta["title"]
        authors = _parse_json(meta["authors"])
        isbn = meta["isbn"]
        publisher = meta["publisher"]
        year = meta["year"]
        markdown_s3_key = meta["markdown_key"]
    else:
        # Книга без метаданных: название из caption/имени файла (placeholder)
        title = card["description"] or card["filename"]
        authors = None
        isbn = None
        publisher = None
        year = None
        markdown_s3_key = None
    return {
        "sha256": card["sha256"],
        "isbn": isbn,
        "markdown_s3_key": markdown_s3_key,
        "title": title,
        "authors": authors,
        "publisher": publisher,
        "year": year,
        "filename": card["filename"],
        "description": card["description"],
    }


async def main() -> None:
    cards_url = _dsn(os.environ["BOOK_CARDS_DATABASE_URL"])
    meta_url = _dsn(os.environ["BOOK_METADATA_DATABASE_URL"])
    index = os.environ.get("OPENSEARCH_INDEX", "homelib")

    cards_db = await asyncpg.connect(cards_url)
    meta_db = await asyncpg.connect(meta_url)
    try:
        cards = await cards_db.fetch(
            "SELECT sha256, filename, description FROM book_cards"
        )
        meta_rows = await meta_db.fetch(
            "SELECT sha256, isbn, markdown_key, title, authors, publisher, year "
            "FROM book_metadata"
        )
        meta_by_sha = {row["sha256"]: dict(row) for row in meta_rows}
    finally:
        await cards_db.close()
        await meta_db.close()

    documents = [_build_document(dict(card), meta_by_sha.get(card["sha256"])) for card in cards]
    with_meta = sum(1 for card in cards if card["sha256"] in meta_by_sha)
    print(
        f"реиндексация: карточек — {len(documents)}, "
        f"с метаданными — {with_meta}, без метаданных — {len(documents) - with_meta}"
    )

    client = _opensearch_client()
    try:
        # _id = sha256: bulk индексирует с заменой документа (идемпотентно)
        actions = [
            {"_index": index, "_id": doc["sha256"], "_source": doc}
            for doc in documents
        ]
        success, errors = bulk(client, actions, raise_on_error=False)
        if errors:
            print(f"реиндексация: ошибок индексации — {len(errors)}")
            for err in errors[:5]:
                print(f"  {err}")
        print(f"реиндексация: проиндексировано — {success} из {len(documents)}")
    finally:
        client.close()


if __name__ == "__main__":
    asyncio.run(main())
