# Tasks

## 1. book-metadata: расширение события book.meta_ready

- [x] 1.1 `BookMetaReadyEvent`: добавить поля `publisher` и `year` (`str | None`), включить их в `to_json`; заполнять из записи `BookMetadata` (`metadata.publisher`, `metadata.year`) в `_to_meta_ready_event`. Проверка: юнит-тесты — событие содержит издательство и год, сериализация в JSON.

## 2. book-catalog: каркас и конфигурация

- [x] 2.1 Создать подпроект `services/book-catalog/`: `pyproject.toml` (opensearchpy, aio-pika, fastapi, uvicorn, pydantic-settings; dev: pytest, pytest-asyncio), `src/book_catalog/`, `tests/`, `Dockerfile`. Проверка: `pip install -e .` и запуск `pytest` проходят без ошибок.
- [x] 2.2 Конфигурация `config.py` на pydantic-settings: `OPENSEARCH_URL`, `OPENSEARCH_USER`, `OPENSEARCH_PASSWORD`, `OPENSEARCH_INDEX` (дефолт `homelib`), `OPENSEARCH_VERIFY_CERTS` (дефолт `false`), `RABBITMQ_URL`, `RABBITMQ_EXCHANGE` (дефолт `homelib.ingest`), `PORT` (дефолт 8086), `LOG_LEVEL`, `MAX_ATTEMPTS` (дефолт 5). Проверка: юнит-тест загружает настройки из окружения и падает при отсутствии обязательных полей.

## 3. book-catalog: OpenSearch и RabbitMQ

- [x] 3.1 OpenSearch-хранилище (`opensearch_store.py`): идемпотентное создание индекса с маппингом (text для title/authors/publisher, keyword для isbn/year/sha256/markdown_s3_key), индексация документа (`_id=sha256`), поиск `bool`-запросом по полям. Проверка: тесты с фейковым OpenSearch-клиентом — создание индекса, индексация, дедупликация, поиск по полям.
- [x] 3.2 Слой RabbitMQ: идемпотентное объявление exchange, рабочей очереди `book-catalog.queue` и DLQ `book-catalog.dlq`; консьюмер с manual ack и повторами; отправка в DLQ после исчерпания попыток. Проверка: тесты с фейковым соединением/каналом.

## 4. book-catalog: конвейер, поиск, здоровье и запуск

- [x] 4.1 Конвейер обработки: событие `book.meta_ready` → индексация документа в OpenSearch; идемпотентность повторной обработки. Проверка: тесты конвейера — успех, сбой с повторами, повтор события.
- [x] 4.2 Эндпоинт `POST /search`: валидация тела (необязательные `title/author/isbn/publisher/year`, `limit`), построение bool-запроса, ответ — список книг. Проверка: тесты с TestClient — поиск по одному/нескольким полям, пустой результат, некорректный `limit`.
- [x] 4.3 Health-эндпоинты `/healthz` (liveness) и `/readyz` (readiness с проверкой OpenSearch и RabbitMQ). Проверка: тесты — ready при доступных ресурсах и «не готов» при недоступном.
- [x] 4.4 `main.py`: стартовая проверка ресурсов (OpenSearch, RabbitMQ) и создание индекса, объявление очереди, рабочий цикл потребления, REST-сервер, корректная обработка SIGTERM. Проверка: тесты запуска.

## 5. Интеграционная проверка

- [x] 5.1 Сквозной прогон на тестовых RabbitMQ/OpenSearch: публикация `book.meta_ready` → документ в индексе → `POST /search` по названию/автору/ISBN/издательству/году. Проверка: сквозной прогон и сверка ответа поиска.

## Workflow follow-up

- После проверки и подтверждения пользователя заархивировать изменение `book-catalog-service` (синхронизировать delta-спеки `book-catalog` (новая) и `book-metadata` (MODIFIED) в основные спецификации).
