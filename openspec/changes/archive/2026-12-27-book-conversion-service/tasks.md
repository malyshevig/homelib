# Tasks

## 1. book-converter: каркас, конфигурация и конвертеры

- [x] 1.1 Создать подпроект `services/book-converter/`: `pyproject.toml` (основные: aio-pika, boto3, fastapi, uvicorn, pydantic-settings; extra `conversion`: marker-pdf, pypandoc-binary; dev: pytest, pytest-asyncio, httpx), `src/book_converter/`, `tests/`, `Dockerfile`. Проверка: `pip install -e .` и запуск `pytest` проходят без ошибок.
- [x] 1.2 Конфигурация `config.py` на pydantic-settings: `RABBITMQ_URL`, `RABBITMQ_EXCHANGE` (дефолт `homelib.ingest`), `S3_ENDPOINT_URL`, `S3_BUCKET`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `LOG_LEVEL`, `HEALTH_PORT` (дефолт 8082), `MAX_ATTEMPTS` (дефолт 5). Проверка: юнит-тест загружает настройки из окружения и падает при отсутствии `RABBITMQ_URL`.
- [x] 1.3 Протокол `MarkdownConverter` и адаптеры `MarkerPdfConverter` (ленивый импорт marker) и `PandocEpubConverter` (pypandoc). Проверка: юнит-тесты адаптеров с подменой marker/pandoc (без реальных моделей и бинарников).

## 2. book-converter: S3, события и RabbitMQ

- [x] 2.1 S3-хранилище `BookStorage`: скачивание книги, загрузка Markdown, проверка наличия Markdown (`head_object`), детерминированный ключ `markdown/<sha256>.md`. Проверка: тесты с фейковым S3-клиентом.
- [x] 2.2 События: разбор `BookIngestedEvent` из `book.ingested` (ключ объекта, формат, SHA-256) и сборка `BookConvertedEvent` для `book.converted`. Проверка: тесты разбора и сериализации обоих событий.
- [x] 2.3 Слой RabbitMQ: идемпотентное объявление exchange, рабочей очереди и DLQ `book-converter.dlq`; консьюмер с manual ack, счётчик попыток `x-retry-count`, публикация в `book.converted` и отправка в DLQ после исчерпания попыток. Проверка: тесты с фейковым соединением/каналом.

## 3. book-converter: конвейер, здоровье и запуск

- [x] 3.1 Конвейер конвертации: проверка наличия Markdown → скачивание → проверка формата (pdf/epub, иначе пропуск с логом) → конвертация → загрузка в S3 → публикация `book.converted` → ack; идемпотентность повторной обработки. Проверка: тесты конвейера — успех, неподдерживаемый формат, уже сконвертировано, сбой с повторами.
- [x] 3.2 Health-эндпоинты `/healthz` (liveness) и `/readyz` (readiness с проверкой RabbitMQ и S3). Проверка: тесты — ready при доступных ресурсах и «не готов» при недоступном.
- [x] 3.3 `main.py`: стартовая проверка ресурсов и объявление очереди, рабочий цикл потребления, корректная обработка SIGTERM. Проверка: тесты запуска.

## 4. Интеграционная проверка

- [x] 4.1 Сквозной прогон на тестовых RabbitMQ/S3: событие `book.ingested` → Markdown в S3 → событие `book.converted`. Проверка: сквозной прогон и сверка объектов в S3.

## Workflow follow-up

- После проверки и подтверждения пользователя заархивировать изменение `book-conversion-service` (синхронизировать delta-спеку `book-conversion` в основную спецификацию).