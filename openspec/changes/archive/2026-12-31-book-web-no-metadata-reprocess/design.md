# Design

## Context

См. proposal.md — Why. book-web сейчас только читает: OpenSearch (поиск), PostgreSQL `book_metadata` (авторы/издательства/карточки), `book-cards` (s3_key/mime_type), S3 (первая страница). Это первый изменение, добавляющее book-web **запись** в RabbitMQ (публикация событий конвейера по кнопке в UI).

Существующие источники, на которые опирается фича:
- `book-cards` `GET /v1/books` — список всех импортированных книг (sha256, s3_key, size_bytes, mime_type, description, created_at).
- БД `book_metadata` — таблица `book_metadata` (записи только для книг с найденной библиографией).
- S3 — originals по ключу `books/<sha256>.<ext>`, markdown по ключу `markdown/<sha256>.md`.
- События конвейера: `book.ingested` (потребляет book-converter: нужны sha256, s3_key, mime_type, filename), `book.converted` (потребляют book-metadata и book-indexer: sha256, s3_key, markdown_s3_key, format, converted_at).

## Goals / Non-Goals

**Goals:**
- Показать в UI книги, импортированные, но не дошедшие до каталога (нет записи в `book_metadata`).
- Дать кнопку повторной обработки, публикующую штатное событие конвейера в зависимости от состояния книги.

**Non-Goals:**
- Не менять `book-converter`/`book-metadata`/`book-catalog` (они уже потребляют эти события; идемпотентность по sha256 сохранена).
- Не вводить авторизацию/роли для мутирующего действия (осознанное ограничение dev-контура).
- Не решать продуктовый вопрос «что делать с книгами, которые не обогащаются ни одним источником» (вынесен в открытый вопрос AGENTS.md).

## Decisions

### 1. Источник списка «книги без метаданных» — book-cards минус book_metadata
- Все импортированные книги берём из `book-cards` `GET /v1/books` (он уже хранит все книги, попавшие в систему).
- Множество sha256 с метаданными — новый метод `BookMetadataDB.list_sha256s()` (`SELECT sha256 FROM book_metadata`).
- Разность = книги без метаданных. Альтернатива (OpenSearch) не подходит: в каталоге как раз нет этих книг.

### 2. Признак `has_markdown` — head_object в S3
- Для каждой книги из разности проверяем наличие `markdown/<sha256>.md` через `head_object` (лёгкая операция, дёшево). Это показывает, почему книги нет в каталоге: не сконвертирована vs сконвертирована, но метаданные не найдены.
- Выполняем в потоке (`asyncio.to_thread`), как уже сделано для S3 в `first_page.py`.

### 3. book-web становится продюсером RabbitMQ
- Новая зависимость `aio_pika`; новая настройка `rabbitmq_url` (в `.env`/compose — адрес внешнего брокера).
- Новый модуль `publisher.py`: RobustConnection + durable topic exchange `homelib.ingest` (объявление идемпотентно), метод `publish(routing_key, body)`.
- Альтернатива — публиковать через отдельный сервис: отклонена, т.к. пользователь явно хочет «запись в rabbit по кнопке» без прослойки.

### 4. Логика `POST /api/books/{sha256}/reprocess`
1. Карточка из `book-cards` (`GET /v1/books/{sha256}`); 404 → ответ 404.
2. Проверка markdown в S3 (`head_object markdown/<sha256>.md`).
3. markdown есть → публикуем `book.converted`: `{event_version:1, sha256, s3_key, markdown_s3_key:"markdown/<sha256>.md", format, converted_at}`; `format` выводим из mime_type/расширения s3_key (pdf/epub/fb2/…).
4. markdown нет → публикуем `book.ingested`: `{event_version:1, sha256, s3_key, mime_type, filename}` (converter'у достаточно этих полей; `filename` берём из s3_key при отсутствии).
- Ошибка публикации (RabbitMQ недоступен) → 5xx, процесс не падает (по образцу существующих обработчиков).

### 5. Frontend
- `api.js`: `listBooksWithoutMetadata()`, `reprocessBook(sha256)`.
- Новая страница `NoMetadataPage.jsx`: таблица (sha256 кратко, mime_type, size, created_at, `has_markdown`) + кнопка «Повторить обработку» у строки; после успешного ответа — уведомление.
- `App.jsx`: пункт навигации «Без метаданных» + маршрут `/no-metadata`.

## Risks / Trade-offs

- [book-web — read-only сервис, получает право публикации в очередь] → действие идемпотентно по sha256 (конвертер/metadata пропускают уже обработанное); мутирующая операция закрыта явным эндпоинтом, без авторизации — осознанно для dev-контура.
- [Повторный `book.ingested` без dialog-контекста] → converter извлекает только sha256/s3_key/mime_type/filename; остальные поля события для него не используются.
- [Рассинхрон: книга добавлена в book-cards, но markdown ещё пишется] → `has_markdown` — снимок состояния на момент запроса; повторная обработка всё равно идемпотентна.
- [Новая внешняя зависимость (RabbitMQ) на старте book-web] → проверка доступности в `prepare()` по образцу OpenSearch/S3; при недоступности — понятная StartupError.

## Migration Plan

1. Добавить `aio_pika` в `services/book-web/pyproject.toml`, настройку `rabbitmq_url` в `config.py` и compose/`.env`.
2. Реализовать backend (метод БД, publisher, проверка markdown, 2 эндпоинта) + тесты.
3. Реализовать frontend (страница, кнопка, навигация), собрать SPA.
4. Развернуть book-web; проверить список и повторную обработку на существующих «застрявших» книгах.
5. Откат: revert образа book-web (изменение изолировано в сервисе, схема БД и события не меняются).

## Open Questions

- Не блокирует реализацию: нужна ли авторизация на мутирующий эндпоинт (сейчас — нет, dev-контур).