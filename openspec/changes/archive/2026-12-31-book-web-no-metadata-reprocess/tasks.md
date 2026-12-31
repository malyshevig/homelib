# Tasks

## 1. Зависимости и конфигурация

- [x] 1.1 Добавить `aio_pika` в `services/book-web/pyproject.toml`; настройку `rabbitmq_url` в `config.py`, docker-compose и `.env`. Проверка: `book-web` стартует с новой конфигурацией (без StartupError), зависимость устанавливается в venv.
- [x] 1.2 Проверка доступности RabbitMQ в `prepare()` по образцу OpenSearch/S3. Проверка: юнит-тест `prepare` при недоступном брокере бросает StartupError.

## 2. Доступ к данным

- [x] 2.1 Метод `BookMetadataDB.list_sha256s()` — `SELECT sha256 FROM book_metadata`. Проверка: юнит-тест с фейковой сессией возвращает множество sha256.
- [x] 2.2 Проверка наличия markdown в S3 (`head_object` по ключу `markdown/<sha256>.md`, в потоке через `asyncio.to_thread`). Проверка: юнит-тест с фейковым S3-клиентом (есть/нет объект).

## 3. Publisher RabbitMQ

- [x] 3.1 Модуль `publisher.py`: RobustConnection + идемпотентное объявление durable topic exchange `homelib.ingest` + метод `publish(routing_key, body)`. Проверка: юнит-тест с фейковым каналом (exchange объявлен, сообщение опубликовано с верным routing key).

## 4. API

- [x] 4.1 `GET /api/books/without-metadata`: список из `book-cards /v1/books` минус `list_sha256s()`, с признаком `has_markdown` для каждой книги. Проверка: API-тест с фейковыми book-cards/БД/S3 (разность верна, флаг верен, недоступность book-cards → 5xx).
- [x] 4.2 `POST /api/books/{sha256}/reprocess`: карточка из book-cards (404 → 404), проверка markdown в S3 → публикация `book.converted` (markdown есть) или `book.ingested` (markdown нет). Проверка: API-тест с фейками (обе ветки, 404, недоступный RabbitMQ → 5xx).

## 5. Frontend

- [x] 5.1 `api.js`: функции `listBooksWithoutMetadata()` и `reprocessBook(sha256)`. Проверка: функции экспортируются и обращаются к верным эндпоинтам.
- [x] 5.2 Страница `NoMetadataPage.jsx`: таблица книг (sha256, mime_type, size, created_at, has_markdown) + кнопка «Повторить обработку» с уведомлением об успехе. Проверка: страница рендерит список и вызывает `reprocessBook` по клику.
- [x] 5.3 `App.jsx`: пункт навигации «Без метаданных» + маршрут `/no-metadata`. Проверка: маршрут доступен из навигации.
- [x] 5.4 Сборка SPA (`npm run build`) и копирование в `static`. Проверка: сборка проходит, `dist/` обновлён.

## 6. Интеграционная проверка

- [x] 6.1 Развернуть book-web и проверить на реальных «застрявших» книгах: список показывает книги без записи в meta; кнопка публикует событие (видно в RabbitMQ/очереди); повторная обработка ведёт к обогащению (есть markdown) или конвертации (нет). Проверка: ручная проверка + событие появляется в очереди.

## Workflow follow-up

- После реализации и проверки — архивировать изменение (`openspec archive`) и синхронизировать дельта-спеку в основную `openspec/specs/book-web/spec.md`.