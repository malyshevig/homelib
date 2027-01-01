"""Разовое восстановление ``book_cards`` из ``ingested_messages``.

Если таблица ``book_cards`` сброшена (или неполна), у уже импортированных
книг нет карточек: они есть в ``ingested_messages`` и в S3, но не в
book-cards — скачивание отдаёт 404, каталог неполон.

Скрипт читает уникальные книги (book_sha256, filename, caption) из БД
telegram-book-ingest (booklib) и для книг без карточки создаёт её:

* ``s3_key`` выводится по формату ключа ``books/<sha256><ext>``; если объект
  с таким ключом не найден, ключ ищется по префиксу ``books/<sha256>``;
* ``size_bytes`` и ``mime_type`` берутся из S3 (head_object);
* ``description`` — caption сообщения Telegram, ``filename`` — имя файла.

Карточка создаётся только если объект есть в S3; книг без объекта скрипт
лишь сообщает их количество. Идемпотентен — повторный запуск безопасен
(ON CONFLICT DO NOTHING).

Запуск (однократно; URL в формате SQLAlchemy или обычном postgresql):

    TELEGRAM_DATABASE_URL=postgresql+asyncpg://user:pass@host:5432/booklib \
    BOOK_CARDS_DATABASE_URL=postgresql+asyncpg://user:pass@host:5432/book_cards \
    S3_ENDPOINT_URL=http://localhost:9100 S3_BUCKET=homelib \
    S3_ACCESS_KEY=... S3_SECRET_KEY=... \
    python scripts/restore_cards.py
"""

import asyncio
import os
from datetime import datetime, timezone
from pathlib import Path

import asyncpg
import boto3
from botocore.exceptions import ClientError


def _dsn(url: str) -> str:
    """Приводит SQLAlchemy URL (postgresql+asyncpg://) к DSN для asyncpg."""
    return url.replace("postgresql+asyncpg://", "postgresql://")


def _s3_client():
    """S3-клиент по переменным окружения (endpoint, ключи, бакет)."""
    return boto3.client(
        "s3",
        endpoint_url=os.environ["S3_ENDPOINT_URL"],
        aws_access_key_id=os.environ["S3_ACCESS_KEY"],
        aws_secret_access_key=os.environ["S3_SECRET_KEY"],
    )


def _head_or_find(s3, bucket: str, sha256: str, filename: str) -> tuple[str, int, str] | None:
    """Возвращает (s3_key, size_bytes, mime_type) объекта книги или ``None``.

    Сначала пробует ключ ``books/<sha256><ext>``; если объекта нет — ищет
    по префиксу ``books/<sha256>`` (расхождение расширения имени файла).
    """
    suffix = Path(filename).suffix.lower()
    key = f"books/{sha256}{suffix}"
    try:
        head = s3.head_object(Bucket=bucket, Key=key)
        return key, head["ContentLength"], head.get("ContentType", "application/octet-stream")
    except ClientError as exc:
        if exc.response["Error"]["Code"] not in ("404", "NoSuchKey"):
            raise
    # Ключ не угадан — ищем объект по префиксу sha256
    found = s3.list_objects_v2(Bucket=bucket, Prefix=f"books/{sha256}", MaxKeys=1)
    contents = found.get("Contents") or []
    if not contents:
        return None
    key = contents[0]["Key"]
    head = s3.head_object(Bucket=bucket, Key=key)
    return key, head["ContentLength"], head.get("ContentType", "application/octet-stream")


async def main() -> None:
    telegram_url = _dsn(os.environ["TELEGRAM_DATABASE_URL"])
    cards_url = _dsn(os.environ["BOOK_CARDS_DATABASE_URL"])
    bucket = os.environ["S3_BUCKET"]
    s3 = _s3_client()

    tg = await asyncpg.connect(telegram_url)
    cards = await asyncpg.connect(cards_url)
    try:
        # По одной записи на книгу: имя файла и caption (MAX берёт непустое,
        # если оно есть хоть у одной записи книги)
        rows = await tg.fetch(
            """
            SELECT book_sha256, MAX(filename) AS filename, MAX(caption) AS caption
            FROM ingested_messages
            GROUP BY book_sha256
            """
        )
        existing = {
            row["sha256"]
            for row in await cards.fetch("SELECT sha256 FROM book_cards")
        }
        missing = [row for row in rows if row["book_sha256"] not in existing]
        print(
            f"восстановление: книг в ingested_messages — {len(rows)}, "
            f"карточек уже есть — {len(existing)}, без карточки — {len(missing)}"
        )

        restored = 0
        no_object = 0
        now = datetime.now(timezone.utc)
        for row in missing:
            sha256 = row["book_sha256"]
            located = _head_or_find(s3, bucket, sha256, row["filename"])
            if located is None:
                no_object += 1
                print(f"  пропуск {sha256[:12]}…: объект не найден в S3")
                continue
            key, size, mime = located
            await cards.execute(
                "INSERT INTO book_cards "
                "(sha256, s3_key, size_bytes, mime_type, description, filename, created_at) "
                "VALUES ($1, $2, $3, $4, $5, $6, $7) "
                "ON CONFLICT (sha256) DO NOTHING",
                sha256,
                key,
                size,
                mime,
                row["caption"],
                row["filename"],
                now,
            )
            restored += 1
        print(
            f"восстановление: создано карточек — {restored}, "
            f"без объекта в S3 — {no_object}"
        )
    finally:
        await tg.close()
        await cards.close()


if __name__ == "__main__":
    asyncio.run(main())
