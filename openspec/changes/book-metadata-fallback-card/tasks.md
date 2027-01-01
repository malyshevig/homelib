# Tasks

## 1. book-metadata: схема и модель

- [x] 1.1 Миграция Alembic: `book_metadata.isbn` → nullable (`ALTER TABLE book_metadata ALTER COLUMN isbn DROP NOT NULL`) с корректным `downgrade`. Проверка: `alembic upgrade head` и `alembic downgrade -1` проходят на тестовой БД.
- [x] 1.2 Модель `BookMetadata.isbn` → `Mapped[str | None]`, `nullable=True`. Проверка: юнит-тест создаёт и сохраняет запись с `isbn=None`.

## 2. book-conversion: проброс caption/filename

- [x] 2.1 `BookIngestedEvent` разбирает опциональное поле `caption`; `BookConvertedEvent` содержит `caption` и `filename` и сериализует их в JSON. Проверка: юнит-тест round-trip `from_json`/`to_json` с `caption`/`filename` (в т.ч. отсутствие полей → `None`).
- [x] 2.2 Конвейер конвертера пробрасывает `caption`/`filename` из входного `book.ingested` в публикуемое `book.converted`. Проверка: юнит-тест `process_message` — опубликованное событие содержит `caption`/`filename` входного события.

## 3. book-metadata: карточка без библиографии и дообогащение

- [x] 3.1 `ConvertedBookEvent` разбирает опциональные `caption`/`filename`. Проверка: юнит-тест `from_json` (поля есть/нет).
- [x] 3.2 Слой `db`: функции `get_by_sha256` (вернуть запись) и `update_metadata` (обновление на месте, без дубликата). Проверка: юнит-тест с фейковой сессией.
- [x] 3.3 Конвейер: если ISBN не извлечён или не найден ни в одном сервисе — создать placeholder-карточку (`title = caption or filename`, `isbn` = извлечённый или `None`, `source = "telegram"`) и опубликовать `book.meta_ready` с `isbn = null`. Проверка: юнит-тест обеих веток (нет ISBN; ISBN не найден).
- [x] 3.4 Конвейер: дообогащение — существующая запись `source = "telegram"` и метаданные найдены → обновить на месте (`source` → имя сервиса); не найдены → без изменений; обогащённая запись → пропуск. Проверка: юнит-тест трёх сценариев.
- [x] 3.5 `BookMetaReadyEvent.isbn` → `str | None`; `to_json` допускает `isbn = null`.
- [x] 3.6 `cards_client.py`: асинхронный HTTP-клиент book-cards (`get_description(sha256) -> str | None`), best-effort (при ошибке/404 — `None`); `httpx` перенести из dev в основные зависимости.
- [x] 3.7 Настройка `book_cards_url`; конвейер разрешает название карточки по цепочке `caption → filename → description из book-cards`; main строит клиент и передаёт в `process_event`; `BOOK_CARDS_URL` в docker-compose. Проверка: юнит-тест сериализации с `isbn=None`.

## 4. book-catalog: допуск isbn = null

- [x] 4.1 `MetaReadyEvent.from_json` читает `isbn` через `data.get("isbn")` (не падает при `null`/отсутствии). Проверка: юнит-тест разбора события с `isbn = null`.

## 5. book-web: caption в публикуемых событиях

- [x] 5.1 `BookEventPublisher.publish_converted`/`publish_ingested` принимают и сериализуют `caption`; эндпоинт репроцессинга передаёт `caption = card.description`. Проверка: API-тест с фейковым каналом — опубликованное событие содержит `caption` из карточки.

## 6. Интеграционная проверка

- [x] 6.1 Пересобрать образы (book-converter, book-metadata, book-catalog, book-web), применить миграцию, задеплоить; репроцессить книги без метаданных. Проверка: книги с найденными метаданными обогащены и в каталоге/поиске; остальные получили placeholder-карточки (`source = "telegram"`) с названием из caption/имени файла и видны в каталоге.

## Workflow follow-up

- После реализации и проверки — архивировать изменение (`openspec archive`) и синхронизировать дельта-спеки в основные (`openspec/specs/{book-metadata,book-conversion,book-catalog,book-web}/spec.md`).