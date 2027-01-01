"""Разовый backfill ``book_cards.filename`` и ``book_cards.description``.

Читает пары (book_sha256, filename, caption) из БД telegram-book-ingest (booklib)
и заполняет у карточек ``filename`` и ``description`` (caption сообщения Telegram),
если они ещё не заданы. Уже заполненные значения не затираются (COALESCE).
Идемпотентен — повторный запуск безопасен.

Запуск (однократно при деплое; URL в формате SQLAlchemy или обычном postgresql):

    TELEGRAM_DATABASE_URL=postgresql+asyncpg://user:pass@host:5432/booklib \
    BOOK_CARDS_DATABASE_URL=postgresql+asyncpg://user:pass@host:5432/book_cards \
    python scripts/backfill_filename.py
"""

import asyncio
import os

import asyncpg


def _dsn(url: str) -> str:
    """Приводит SQLAlchemy URL (postgresql+asyncpg://) к DSN для asyncpg."""
    return url.replace("postgresql+asyncpg://", "postgresql://")


async def main() -> None:
    telegram_url = _dsn(os.environ["TELEGRAM_DATABASE_URL"])
    cards_url = _dsn(os.environ["BOOK_CARDS_DATABASE_URL"])

    tg = await asyncpg.connect(telegram_url)
    cards = await asyncpg.connect(cards_url)
    try:
        # По одной записи на книгу: имя файла и caption. MAX берёт непустое
        # значение, если оно есть хоть у одной записи книги (самая ранняя запись
        # может быть без caption).
        rows = await tg.fetch(
            """
            SELECT book_sha256, MAX(filename) AS filename, MAX(caption) AS caption
            FROM ingested_messages
            GROUP BY book_sha256
            """
        )
        matched = 0
        for row in rows:
            # filename: заполняем только если пуст; description: заполняем если
            # пуст/NULL (пустая строка приравнивается к NULL через NULLIF)
            status = await cards.execute(
                "UPDATE book_cards SET "
                "filename = COALESCE(filename, $1), "
                "description = COALESCE(NULLIF(description, ''), $2) "
                "WHERE sha256 = $3",
                row["filename"],
                row["caption"],
                row["book_sha256"],
            )
            if status == "UPDATE 1":
                matched += 1
        print(
            f"backfill: книг в ingested_messages — {len(rows)}, "
            f"обновлено карточек — {matched}"
        )
    finally:
        await tg.close()
        await cards.close()


if __name__ == "__main__":
    asyncio.run(main())