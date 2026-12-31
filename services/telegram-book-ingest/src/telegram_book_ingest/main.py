"""Точка запуска сервиса telegram-book-ingest.

Порядок старта: настройки → внешние ресурсы и миграции → папка чатов →
первичная загрузка истории → live-обход → фоновый ретрай публикаций.
По SIGTERM сервис корректно завершается: курсоры уже сохранены в БД после
каждого сообщения, поэтому перезапуск продолжает с них без потерь.
"""

import asyncio
import logging
import os
import signal
from datetime import datetime, timezone

import uvicorn
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from telegram_book_ingest import bootstrap, db, pipeline
from telegram_book_ingest.book_cards_client import BookCardsClient
from telegram_book_ingest.collector import _peer, collect_dialog, telethon_iterate
from telegram_book_ingest.config import Settings
from telegram_book_ingest.folder import FolderDialog, FolderEmpty, FolderNotFound, list_folder_dialogs
from telegram_book_ingest.health import create_health_app
from telegram_book_ingest.models import Dialog, IngestedMessage
from telegram_book_ingest.publisher import AioPikaSender, BookEvent, BookPublisher
from telegram_book_ingest.storage import BookStorage
from telegram_book_ingest.telegram_client import create_client, from_telethon_message
from telegram_book_ingest.tracing import setup_tracing

logger = logging.getLogger(__name__)


class StartupError(Exception):
    """Ошибка подготовки к запуску: ресурсы, миграции или папка."""


async def check_migrations(database_url: str) -> None:
    """Проверяет, что миграции применены; иначе указывает команду."""
    engine = create_async_engine(database_url)
    applied = False
    try:
        async with engine.connect() as connection:
            try:
                await connection.execute(text("SELECT 1 FROM alembic_version LIMIT 1"))
                applied = True
            except Exception:  # noqa: BLE001 — таблицы нет => миграции не применены
                applied = False
    finally:
        await engine.dispose()
    if not applied:
        raise StartupError("Миграции не применены. Выполните: alembic upgrade head")


async def resolve_dialogs(settings: Settings, client):
    """Возвращает диалоги папки; папка не найдена/пуста — понятная ошибка."""
    try:
        return await list_folder_dialogs(client, settings.telegram_folder)
    except FolderNotFound:
        raise StartupError(f"Папка чатов «{settings.telegram_folder}» не найдена в аккаунте")
    except FolderEmpty:
        raise StartupError(f"Папка чатов «{settings.telegram_folder}» не содержит диалогов")


async def prepare(settings: Settings):
    """Готовит внешние ресурсы и возвращает клиент и диалоги папки."""
    await bootstrap.initialize(settings)
    await check_migrations(settings.database_url)
    client = create_client(settings)
    await client.connect()
    dialogs = await resolve_dialogs(settings, client)
    logger.info("Папка %r: найдено диалогов: %d", settings.telegram_folder, len(dialogs))
    return client, dialogs


def install_signal_handler(shutdown: asyncio.Event) -> None:
    """Ставит обработчик SIGTERM/SIGINT, выставляющий флаг остановки."""
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, shutdown.set)


def _make_s3_client(settings: Settings):
    """boto3-клиент S3 по настройкам сервиса."""
    import boto3

    return boto3.client(
        "s3",
        endpoint_url=settings.s3_endpoint_url,
        aws_access_key_id=settings.s3_access_key,
        aws_secret_access_key=settings.s3_secret_key,
    )


def _health_port() -> int:
    """Порт health-эндпоинтов из окружения (по умолчанию 8080)."""
    return int(os.environ.get("HEALTH_PORT", "8080"))


async def _check_database(engine) -> bool:
    """PostgreSQL доступен: лёгкий запрос SELECT 1."""
    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
        return True
    except Exception:  # noqa: BLE001 — недоступность БД = not ready
        return False


async def _check_s3(client, bucket: str) -> bool:
    """S3 доступен: бакет существует (boto3 синхронный — выносим в поток)."""
    try:
        await asyncio.to_thread(client.head_bucket, Bucket=bucket)
        return True
    except Exception:  # noqa: BLE001 — недоступность S3 = not ready
        return False


async def _check_broker(connection) -> bool:
    """RabbitMQ доступен: соединение не закрыто."""
    return not getattr(connection, "is_closed", False)


async def _resolve_title(client, dialog) -> str | None:
    """Имя диалога из Telethon; при ошибке — None (имя не должно ронять обработку)."""
    try:
        entity = await client.get_entity(_peer(dialog))
        return getattr(entity, "title", None) or getattr(entity, "first_name", None)
    except Exception:  # noqa: BLE001 — имя диалога нужно только для логов
        return None


def _log_message(dialog_id: int, message) -> None:
    """Логирует полученное сообщение: id, дата, тип медиа и начало caption."""
    media = getattr(message, "media", None)
    media_type = type(media).__name__ if media is not None else "нет"
    caption = (getattr(message, "message", None) or "")[:80]
    logger.info(
        "Диалог %s: сообщение id=%s дата=%s медиа=%s caption=%r",
        dialog_id, message.id, message.date, media_type, caption,
    )


async def _process_dialog(client, session_factory, storage, publisher, cards_client, settings, dialog, shutdown):
    """Первичная загрузка истории и live-обход одного диалога."""
    title = await _resolve_title(client, dialog)
    async with session_factory() as session:
        row = await db.get_or_create_dialog(
            session, dialog_id=dialog.id, kind=dialog.kind, title=title
        )
        await session.commit()
        cursor = await db.get_cursor(session, dialog.id)
    logger.info(
        "Диалог %s (%s): старт обработки, курсор=%s",
        dialog.id, title or dialog.kind, cursor,
    )
    # Новый диалог (cursor=None) стартует с первого сообщения; существующий — с курсора
    start = cursor

    async def on_message(telethon_message):
        if shutdown.is_set():
            return
        _log_message(dialog.id, telethon_message)
        async with session_factory() as session:
            await pipeline.process_message(
                message=from_telethon_message(telethon_message),
                dialog_id=dialog.id,
                dialog_title=title,
                dialog_type=dialog.kind,
                message_id=telethon_message.id,
                download=lambda candidate: client.iter_download(telethon_message),
                storage=storage,
                session=session,
                publisher=publisher,
                cards_client=cards_client,
                max_size_mb=settings.max_file_size_mb,
            )
            await session.commit()

    await collect_dialog(
        dialog=dialog,
        iterate=telethon_iterate(client, dialog),
        cursor=start,
        on_message=on_message,
        should_stop=shutdown.is_set,
    )


async def _republish_pending(session_factory, publisher, cards_client, shutdown):
    """Фоновый ретрай записей со статусом pending без повторного скачивания.

    Метаданные книги (ключ объекта, размер, MIME) берутся из сервиса карточек
    book-cards — он является источником истины после выноса карточек из БД.
    """
    while not shutdown.is_set():
        async with session_factory() as session:
            rows = (
                await session.execute(
                    select(IngestedMessage, Dialog)
                    .join(Dialog, IngestedMessage.dialog_id == Dialog.id)
                    .where(IngestedMessage.publish_status == "pending")
                    .limit(50)
                )
            ).all()
            for message, dialog in rows:
                try:
                    card = await cards_client.get_card(message.book_sha256)
                    if card is None:
                        logger.warning(
                            "Карточка %s не найдена в book-cards, ретрай пропущен",
                            message.book_sha256,
                        )
                        continue
                    await publisher.publish(
                        BookEvent(
                            dialog_id=dialog.id,
                            dialog_title=dialog.title,
                            dialog_type=dialog.kind,
                            message_id=message.message_id,
                            message_date=message.message_date,
                            caption=message.caption,
                            filename=message.filename,
                            mime_type=card.get("mime_type"),
                            size_bytes=card["size_bytes"],
                            sha256=message.book_sha256,
                            s3_key=card["s3_key"],
                            ingested_at=message.created_at,
                        )
                    )
                except Exception:  # noqa: BLE001 — ретрай на следующем витке
                    logger.exception("Ретрай публикации %s не удался", message.id)
                    continue
                message.publish_status = "published"
                message.published_at = datetime.now(timezone.utc)
            await session.commit()
        try:
            await asyncio.wait_for(shutdown.wait(), timeout=30)
        except asyncio.TimeoutError:
            pass


async def run(settings: Settings) -> None:
    """Основной цикл: подготовка, обход диалогов, ретрай, корректное завершение."""
    shutdown = asyncio.Event()
    install_signal_handler(shutdown)
    client, dialogs = await prepare(settings)

    engine = create_async_engine(settings.database_url)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    s3_client = _make_s3_client(settings)
    storage = BookStorage(s3_client, settings.s3_bucket, settings.max_file_size_mb)
    connection = await _connect_broker(settings)
    channel = await connection.channel()
    publisher = BookPublisher(AioPikaSender(channel, settings.rabbitmq_exchange))
    cards_client = BookCardsClient(settings.book_cards_url)

    health_app = create_health_app(
        {
            "postgres": lambda: _check_database(engine),
            "s3": lambda: _check_s3(s3_client, settings.s3_bucket),
            "broker": lambda: _check_broker(connection),
        }
    )
    health_server = uvicorn.Server(
        uvicorn.Config(health_app, host="0.0.0.0", port=_health_port(), log_level="warning")
    )
    health_task = asyncio.create_task(health_server.serve())
    retry_task = asyncio.create_task(
        _republish_pending(session_factory, publisher, cards_client, shutdown)
    )

    try:
        for dialog in dialogs:
            if shutdown.is_set():
                break
            await _process_dialog(
                client, session_factory, storage, publisher, cards_client, settings, dialog, shutdown
            )
    finally:
        shutdown.set()
        await retry_task
        health_server.should_exit = True
        await health_task
        await channel.close()
        await connection.close()
        await cards_client.aclose()
        await client.disconnect()
        await engine.dispose()
    logger.info("Сервис завершён")


async def _connect_broker(settings: Settings):
    """Соединение RabbitMQ по настройкам сервиса."""
    import aio_pika

    return await aio_pika.connect_robust(settings.rabbitmq_url)


def main() -> None:
    """Синхронная точка входа: логирование, настройки, запуск цикла."""
    logging.basicConfig(level=logging.INFO)
    settings = Settings()
    setup_tracing("telegram-book-ingest", settings.tracing_endpoint, settings.tracing_enabled)
    try:
        asyncio.run(run(settings))
    except StartupError as exc:
        logger.critical("Запуск невозможен: %s", exc)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()