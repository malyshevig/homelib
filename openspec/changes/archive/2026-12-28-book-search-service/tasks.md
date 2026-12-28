# Tasks

## 1. book-search: каркас и конфигурация

- [x] 1.1 Создать подпроект `services/book-search/`: `pyproject.toml` (httpx, qdrant-client, fastapi, uvicorn, pydantic-settings; dev: pytest, pytest-asyncio), `src/book_search/`, `tests/`, `Dockerfile`. Проверка: `pip install -e .` и запуск `pytest` проходят без ошибок.
- [x] 1.2 Конфигурация `config.py` на pydantic-settings: `EMBEDDINGS_URL`, `EMBEDDINGS_MODEL` (дефолт `BAAI/bge-m3`), `QDRANT_URL`, `QDRANT_COLLECTION` (дефолт `homelib`), `QDRANT_API_KEY` (опционально), `PORT` (дефолт 8085), `LOG_LEVEL`, `MAX_ATTEMPTS` (дефолт 5). Проверка: юнит-тест загружает настройки из окружения и падает при отсутствии обязательных полей.

## 2. book-search: эмбеддинги и Qdrant

- [x] 2.1 Эмбеддинг запроса (`embeddings.py`): `POST {EMBEDDINGS_URL}/embeddings` через httpx (один текст), повторы с backoff при сетевом сбое / 429 в пределах `MAX_ATTEMPTS`. Проверка: юнит-тесты с подменой httpx — успех, ошибка с повторами, исчерпание попыток.
- [x] 2.2 Поиск в Qdrant (`qdrant_store.py`): `search` по вектору запроса (`limit=top_k`, `with_payload=True`, `with_vector=True`), проверка существования коллекции. Проверка: тесты с фейковым Qdrant-клиентом — результаты, меньше `top_k`, коллекции нет.

## 3. book-search: REST API и здоровье

- [x] 3.1 Эндпоинт `POST /search`: валидация тела (непустой `query`, `top_k` целое `[1, 100]` → иначе 422), ответ 200 — JSON-массив `[{vector, text, sha256, markdown_s3_key}]`. Проверка: тесты с TestClient — успех, пустой запрос, некорректный `top_k`, меньше результатов чем `top_k`.
- [x] 3.2 Обработка ошибок запросов: сбой модели после исчерпания попыток → 502, сбой Qdrant → 503; процесс не падает, последующие запросы обслуживаются. Проверка: тесты с падающими зависимостями.
- [x] 3.3 Health-эндпоинты `/healthz` (liveness) и `/readyz` (readiness с проверкой bge-m3 и Qdrant). Проверка: тесты — ready при доступных ресурсах и «не готов» при недоступном.

## 4. book-search: запуск

- [x] 4.1 `main.py`: стартовая проверка ресурсов (bge-m3, Qdrant) и наличие коллекции `homelib` (при отсутствии — понятная ошибка со ссылкой на book-indexer), запуск uvicorn, корректная обработка SIGTERM. Проверка: тесты запуска.

## 5. Интеграционная проверка

- [x] 5.1 Сквозной прогон на тестовых bge-m3/Qdrant (коллекция `homelib`, проиндексированная book-indexer): `POST /search` → массив чанков с векторами и `sha256`. Проверка: сквозной прогон и сверка ответа.

## Workflow follow-up

- После проверки и подтверждения пользователя заархивировать изменение `book-search-service` (синхронизировать delta-спеку `book-search` в основную спецификацию).
