# Tasks

## 1. book-web: каркас и конфигурация

- [x] 1.1 Создать подпроект `services/book-web/`: бэкенд `pyproject.toml` (opensearch-py, sqlalchemy[asyncio]+asyncpg, httpx, boto3, pymupdf, fastapi, uvicorn, pydantic-settings; dev: pytest, pytest-asyncio), `src/book_web/`, `tests/`; фронтенд `frontend/` (React + Vite, `package.json`); Dockerfile multi-stage (сборка фронтенда node → рантайм python со статикой). Проверка: установка бэкенда и `pytest` проходят; фронтенд собирается (`npm run build`).
- [x] 1.2 Конфигурация `config.py` на pydantic-settings: `OPENSEARCH_URL/USER/PASSWORD/INDEX/VERIFY_CERTS`, `BOOK_METADATA_DATABASE_URL`, `BOOK_CARDS_URL`, `S3_ENDPOINT_URL/BUCKET/ACCESS_KEY/SECRET_KEY`, `PORT` (дефолт 8087), `LOG_LEVEL`. Проверка: юнит-тест загружает настройки и падает при отсутствии обязательных полей.

## 2. book-web: слой данных (бэкенд)

- [x] 2.1 Поиск книг через OpenSearch (`search.py`): запрос/список книг по полям из индекса `homelib`. Проверка: тесты с фейковым OpenSearch-клиентом — поиск по полям, пустой запрос (список), пагинация.
- [x] 2.2 Слой БД book-metadata (`db.py`): список уникальных авторов и издательств с префикс-фильтром по первым символам (`q`), карточка книги по sha256 (только чтение, без пагинации). Проверка: тесты на тестовой PostgreSQL — полный список и фильтрация по префиксу.
- [x] 2.3 Клиент book-cards (`cards_client.py`): `GET /v1/books/{sha256}` → s3_key и mime_type. Проверка: тесты с mock-httpx.
- [x] 2.4 Рендер первой страницы PDF (`first_page.py`): скачать оригинал из S3, отрендерить страницу 0 в PNG через PyMuPDF; для не-PDF — заглушка/обложка. Проверка: тесты с фейковым S3 и сгенерированным PDF.

## 3. book-web: API и здоровье

- [x] 3.1 JSON API (`api.py`): `GET /api/books?q=&limit=&offset=`, `/api/authors?q=`, `/api/publishers?q=` (префикс-фильтр), `/api/books/{sha256}`, `/api/books/{sha256}/first-page`; обработка «не найдено» и сбоев источников. Проверка: тесты с TestClient.
- [x] 3.2 Health-эндпоинты `/healthz` (liveness) и `/readyz` (readiness: OpenSearch, S3). Проверка: тесты — ready при доступных ресурсах и «не готов» при недоступном.

## 4. book-web: фронтенд (React SPA)

- [x] 4.1 Каркас фронтенда: Vite + React, маршрутизация (книги/авторы/издательства/карточка), клиент API. Проверка: `npm run build` проходит.
- [x] 4.2 Представление «Список книг» с поиском по всем полям. Проверка: сборка + интеграционная проверка.
- [x] 4.3 Представления «Авторы» и «Издательства»: списки с поиском по первым символам (поле ввода с префикс-фильтрацией, без пагинации). Проверка: сборка + интеграционная проверка.
- [x] 4.4 Представление «Карточка книги» с первой страницей PDF (или заглушкой). Проверка: сборка + интеграционная проверка.

## 5. book-web: запуск

- [x] 5.1 `main.py`: стартовая проверка ресурсов (OpenSearch, S3), uvicorn (API + раздача статики SPA), корректная обработка SIGTERM. Проверка: тесты запуска.

## 6. Интеграционная проверка

- [x] 6.1 Сквозной прогон на реальных OpenSearch/S3/book-metadata/book-cards: поиск книги, списки авторов и издательств, карточка, первая страница PDF. Проверка: сквозной прогон и сверка ответов API.

## Workflow follow-up

- После проверки и подтверждения пользователя заархивировать изменение `book-web-ui` (синхронизировать delta-спеку `book-web` в основную спецификацию).
