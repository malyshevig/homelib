# Tasks

## 1. book-cards: каркас, модель данных и миграции

- [x] 1.1 Создать подпроект `services/book-cards/`: `pyproject.toml` (FastAPI, SQLAlchemy 2.0 async, asyncpg, Alembic, pydantic-settings, pytest, httpx), `src/book_cards/`, `tests/`, `Dockerfile`. Проверка: `pip install -e .` и запуск `pytest` проходят без ошибок.
- [x] 1.2 Конфигурация `config.py` на pydantic-settings: `DATABASE_URL`, `LOG_LEVEL`, порт приложения. Проверка: юнит-тест загружает настройки из переменных окружения и падает при отсутствии `DATABASE_URL`.
- [x] 1.3 Модель SQLAlchemy `BookCard` (`sha256` CHAR(64) PK, `s3_key`, `size_bytes`, `mime_type`, `created_at`) и `Base`. Проверка: юнит-тест создаёт таблицу и запись книги в тестовой БД.
- [x] 1.4 Миграция Alembic, создающая таблицу `book_cards`. Проверка: `alembic upgrade head` создаёт таблицу, `alembic downgrade base` откатывает её.

## 2. book-cards: REST API и здоровье

- [x] 2.1 Pydantic-схемы: `BookCardCreate` (`sha256`, `s3_key`, `size_bytes`, `mime_type`), `BookCardRead`, `BookCardUpdate` (`mime_type`). Проверка: тесты схем — валидный `sha256` проходит, невалидный (не 64 hex-символа) отклоняется.
- [x] 2.2 Слой CRUD: создание/upsert по `sha256`, чтение, список с пагинацией, обновление `mime_type`, удаление. Проверка: юнит-тесты на тестовой БД, включая повторный `sha256` без дубликата.
- [x] 2.3 FastAPI-приложение и эндпоинты `/v1/books`: `POST`, `GET /{sha256}`, `GET` (список), `PATCH /{sha256}`, `DELETE /{sha256}`. Проверка: тесты эндпоинтов через httpx/TestClient — создание, чтение, 404 для отсутствующей, идемпотентный `POST`, обновление и удаление.
- [x] 2.4 Health-эндпоинты `/healthz` (liveness) и `/readyz` (readiness с проверкой БД). Проверка: тесты — ready при доступной БД и «не готов» при недоступной.
- [x] 2.5 Проверка при старте: применённые миграции и доступность БД. Проверка: тест, что запуск без применённых миграций завершается с понятной ошибкой.

## 3. telegram-book-ingest: клиент и конвейер

- [x] 3.1 Добавить зависимость `httpx` и настройку `BOOK_CARDS_URL` в `config.py`. Проверка: тест конфигурации читает адрес сервиса карточек из окружения.
- [x] 3.2 Клиент `BookCardsClient`: `get_card(sha256)` и `create_card(...)` с обработкой ошибок и таймаутом. Проверка: юнит-тесты клиента с подменой транспорта (успех, 404, недоступность).
- [x] 3.3 Обновить `pipeline.process_message`: сохранять карточку через клиент до локальной транзакции; при недоступности сервиса карточки курсор не сдвигается. Проверка: тесты конвейера — успешный путь и путь при недоступном сервисе карточек.

## 4. telegram-book-ingest: очистка схемы и миграции

- [x] 4.1 Удалить модель `BookFile` и прямую запись в `book_files` из `db.py`/`models.py`. Проверка: тесты `db.py` проходят без таблицы `book_files`.
- [x] 4.2 Миграция `ingest`, удаляющая таблицу `book_files` и FK `ingested_messages.book_sha256`. Проверка: `alembic upgrade head` применяет миграцию, `ingested_messages` остаётся без FK.
- [x] 4.3 Обновить тесты `telegram-book-ingest` под новый поток. Проверка: `pytest` в `services/telegram-book-ingest` проходит полностью.

## 5. Перенос данных и интеграционная проверка

- [x] 5.1 Перенести существующие данные `booklib.book_files` в `book_cards` (при наличии записей). Проверка: количество записей совпадает, контрольная запись сверена.
- [x] 5.2 Интеграционная проверка: `ingest` сохраняет карточку через REST API, карточка появляется в `book_cards`, сообщение фиксируется в `ingested_messages`. Проверка: сквозной прогон на тестовых внешних ресурсах.

## Workflow follow-up

- После проверки и подтверждения пользователя заархивировать изменение `book-cards-crud-service` (синхронизировать delta-спеки `book-cards` и `telegram-book-ingest` в основные спецификации).