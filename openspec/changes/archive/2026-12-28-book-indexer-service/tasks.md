# Tasks

## 1. book-indexer: каркас и конфигурация

- [x] 1.1 Создать подпроект `services/book-indexer/`: `pyproject.toml` (aio-pika, boto3, httpx, qdrant-client, fastapi, uvicorn, pydantic-settings; dev: pytest, pytest-asyncio), `src/book_indexer/`, `tests/`, `Dockerfile`. Проверка: `pip install -e .` и запуск `pytest` проходят без ошибок.
- [x] 1.2 Конфигурация `config.py` на pydantic-settings: `RABBITMQ_URL`, `RABBITMQ_EXCHANGE` (дефолт `homelib.ingest`), `S3_ENDPOINT_URL`, `S3_BUCKET`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `EMBEDDINGS_URL`, `EMBEDDINGS_MODEL` (дефолт `BAAI/bge-m3`), `QDRANT_URL`, `QDRANT_COLLECTION` (дефолт `homelib`), `QDRANT_API_KEY`, `CHUNK_SIZE`, `CHUNK_OVERLAP`, `EMBED_BATCH_SIZE`, `LOG_LEVEL`, `HEALTH_PORT` (дефолт 8084), `MAX_ATTEMPTS` (дефолт 5). Проверка: юнит-тест загружает настройки из окружения и падает при отсутствии обязательных полей.

## 2. book-indexer: чанкинг и эмбеддинги

- [x] 2.1 Разбиение Markdown на чанки по размеру с overlap (`chunking.py`): деление на абзацы, укладка абзацев в чанки, разрез длинного абзаца с overlap. Проверка: юнит-тесты — длинный текст, короткий текст, пустой текст, наличие перекрытия.
- [x] 2.2 Получение эмбеддингов через bge-m3 (`embeddings.py`): `POST {EMBEDDINGS_URL}/embeddings` через httpx, батчи, повторы с backoff при сетевом сбое / 429. Проверка: юнит-тесты с подменой httpx — успех, батч, ошибка с повторами.

## 3. book-indexer: S3, Qdrant, RabbitMQ

- [x] 3.1 S3-хранилище: скачивание Markdown-файла по ключу из события (`storage.py`). Проверка: тесты с фейковым S3-клиентом.
- [x] 3.2 Qdrant-хранилище (`qdrant_store.py`): идемпотентное создание коллекции `homelib` (1024, Cosine), запись чанков (payload: `sha256`, `text`, `chunk_index`, `markdown_s3_key`), удаление старых чанков по фильтру `sha256`. Проверка: тесты с фейковым Qdrant-клиентом.
- [x] 3.3 Слой RabbitMQ: идемпотентное объявление exchange, рабочей очереди и DLQ `book-indexer.dlq`; консьюмер с manual ack и повторами; отправка в DLQ после исчерпания попыток. Проверка: тесты с фейковым соединением/каналом.

## 4. book-indexer: конвейер, здоровье и запуск

- [x] 4.1 Конвейер обработки: скачивание Markdown → чанкинг → эмбеддинги → удаление старых чанков по sha256 → запись новых → ack; идемпотентность повторной обработки. Проверка: тесты конвейера — успех, сбой с повторами, повтор события.
- [x] 4.2 Health-эндпоинты `/healthz` (liveness) и `/readyz` (readiness с проверкой RabbitMQ, S3, Qdrant и модели). Проверка: тесты — ready при доступных ресурсах и «не готов» при недоступном.
- [x] 4.3 `main.py`: стартовая проверка ресурсов и создание коллекции, объявление очереди, рабочий цикл потребления, корректная обработка SIGTERM. Проверка: тесты запуска.

## 5. Интеграционная проверка

- [x] 5.1 Сквозной прогон на тестовых RabbitMQ/S3/Qdrant/модели: `book.converted` → чанки в коллекции `homelib` со ссылкой `sha256`. Проверка: сквозной прогон и сверка точек в Qdrant.

## Workflow follow-up

- После проверки и подтверждения пользователя заархивировать изменение `book-indexer-service` (синхронизировать delta-спеку `book-indexer` в основную спецификацию).
