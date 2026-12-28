# Tasks

## 1. book-cards: поле description

- [x] 1.1 Модель `BookCard`: колонка `description` (`Text`, nullable); новая ревизия alembic (`add_column`). Проверка: юнит-тест модели; миграция применяется (`alembic upgrade head`) без ошибок.
- [x] 1.2 API: `BookCardCreate.description` (опциональный), `BookCardRead.description`; `repository.create_or_get` принимает `description`; эндпоинт `POST /v1/books` передаёт его. Проверка: тесты — создание с описанием (201 и поле в ответе), создание без описания, `GET` возвращает описание, дедупликация не изменяет существующую карточку.

## 2. telegram-book-ingest: caption как описание

- [x] 2.1 `BookCardsClient.create_card`: параметр `description` включается в payload `POST /v1/books`. Проверка: тесты с mock-httpx — поле в payload, `None` при отсутствии описания.
- [x] 2.2 `pipeline._ensure_card`: передаёт `candidate.caption` как описание карточки. Проверка: тесты конвейера — caption доходит до клиента карточек.

## 3. Интеграционная проверка

- [x] 3.1 book-cards на тестовом PostgreSQL: `alembic upgrade head`, `POST /v1/books` с `description` → 201, `GET /v1/books/{sha256}` → описание возвращено. Проверка: сквозной прогон и сверка ответа.

## Workflow follow-up

- После проверки и подтверждения пользователя заархивировать изменение `book-card-description` (синхронизировать delta-спеки `book-cards` и `telegram-book-ingest` в основные спецификации).
