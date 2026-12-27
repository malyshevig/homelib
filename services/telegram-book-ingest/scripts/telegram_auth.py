"""Одноразовая интерактивная авторизация Telethon для получения StringSession.

Запуск (из каталога services/telegram-book-ingest):

    .venv/bin/python scripts/telegram_auth.py

Скрипт спросит номер телефона и код подтверждения из Telegram, выполнит вход
и напечатает готовое значение ``TELEGRAM_SESSION``. Его нужно вставить в
``.env`` вместо ``REPLACE_ME``; после этого скрипт больше не запускается.

``api_id`` и ``api_hash`` берутся из ``.env`` (TELEGRAM_API_ID / TELEGRAM_API_HASH).
"""

import asyncio
import sys
from pathlib import Path

# Запасной путь к пакету, если он не установлен в окружение
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from telethon import TelegramClient
from telethon.sessions import StringSession

from telegram_book_ingest.config import Settings


async def main() -> None:
    """Интерактивный вход и печать StringSession."""
    settings = Settings()
    client = TelegramClient(
        StringSession(), settings.telegram_api_id, settings.telegram_api_hash
    )
    # start() запрашивает номер телефона и код подтверждения
    await client.start()
    session_string = client.session.save()
    await client.disconnect()

    print()
    print("Готово. Вставь значение в .env вместо REPLACE_ME:")
    print()
    print(f"TELEGRAM_SESSION={session_string}")
    print()
    print("Секретную сессию не коммить и не публикуй.")


if __name__ == "__main__":
    asyncio.run(main())