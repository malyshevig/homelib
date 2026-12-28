# Tasks

## 1. book-metadata: каркас, конфигурация и модель данных

- [x] 1.1 Создать подпроект `services/book-metadata/`: `pyproject.toml` (aio-pika, boto3, isbnlib, фиксированный `setuptools<82` из-за `pkg_resources`, sqlalchemy[asyncio], asyncpg, alembic, fastapi, uvicorn, pydantic-settings; dev: pytest, pytest-asyncio, httpx), `src/book_metadata/`, `tests/`, `migrations/`, `Dockerfile`. Проверка: `pip install -e .` и запуск `pytest` проходят без ошибок, `import isbnlib` работает.
- [x] 1.2 Конфигурация `config.py` на pydantic-settings: `RABBITMQ_URL`, `RABBITMQ_EXCHANGE` (дефолт `homelib.ingest`), `S3_ENDPOINT_URL`, `S3_BUCKET`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `DATABASE_URL`, `LOG_LEVEL`, `HEALTH_PORT` (дефолт 8083), `MAX_ATTEMPTS` (дефолт 5). Проверка: юнит-тест загружает настройки из окружения и падает при отсутствии обязательных полей.
- [x] 1.3 Модель SQLAlchemy `BookMetadata` (sha256 UNIQUE, isbn, markdown_key, title, authors JSON, publisher, year, description, cover_url, subjects JSON, source, fetched_at, created_at) и миграция Alembic. Проверка: `alembic upgrade head` создаёт таблицу, `downgrade base` откатывает.

## 2. book-metadata: ISBN и метаданные

- [x] 2.1 Извлечение ISBN из текста Markdown: поиск ISBN-13/ISBN-10, валидация и нормализация через `isbnlib.canonical`, возврат первого корректного ISBN или `None`. Проверка: юнит-тесты — ISBN присутствует, отсутствует, некорректный/грязный текст.
- [x] 2.2 Получение метаданных по ISBN через `isbnlib.meta` с повторами и backoff при сетевых сбоях и rate limit (429). Проверка: юнит-тесты с подменой `isbnlib.meta` (успех, пустой ответ, ошибка с повторами).

## 3. book-metadata: S3, база данных и RabbitMQ

- [x] 3.1 S3-хранилище: скачивание Markdown-файла по ключу из события. Проверка: тесты с фейковым S3-клиентом.
- [x] 3.2 Слой БД: сохранение записи `book_metadata` и проверка наличия записи по `sha256` (идемпотентность). Проверка: интеграционные тесты на тестовой PostgreSQL.
- [x] 3.3 Слой RabbitMQ: идемпотентное объявление exchange, рабочей очереди и DLQ `book-metadata.dlq`; консьюмер с manual ack и счётчиком попыток `x-retry-count`; отправка в DLQ после исчерпания попыток. Проверка: тесты с фейковым соединением/каналом.

## 4. book-metadata: конвейер, здоровье и запуск

- [x] 4.1 Конвейер обработки: проверка существующей записи → скачивание Markdown → извлечение ISBN (пропуск при отсутствии) → получение метаданных (пропуск при «не найдено») → сохранение в БД → ack; идемпотентность повторной обработки. Проверка: тесты конвейера — успех, нет ISBN, ISBN не найден, сбой с повторами, повтор события.
- [x] 4.2 Health-эндпоинты `/healthz` (liveness) и `/readyz` (readiness с проверкой RabbitMQ, S3 и PostgreSQL). Проверка: тесты — ready при доступных ресурсах и «не готов» при недоступном.
- [x] 4.3 `main.py`: стартовая проверка ресурсов и миграций, объявление очереди, рабочий цикл потребления, корректная обработка SIGTERM. Проверка: тесты запуска.

## 5. Интеграционная проверка

- [x] 5.1 Сквозной прогон на тестовых RabbitMQ/S3/PostgreSQL: событие `book.converted` → запись в `book_metadata` с ISBN и метаданными. Проверка: сквозной прогон и сверка записи в БД.

## Workflow follow-up

- После проверки и подтверждения пользователя заархивировать изменение `book-metadata-service` (синхронизировать delta-спеку `book-metadata` в основную спецификацию).