# Tasks

## 1. MetadataClient — REST-клиент метаданных

- [x] 1.1 Новый модуль `services/book-metadata/src/book_metadata/metadata_client.py`: класс `MetadataClient(base_url, timeout=..., http_client=None)` на `httpx.AsyncClient` (по образцу `BookCardsClient`). Метод `async fetch_metadata(isbn, *, max_attempts=5) -> tuple[dict, str] | None`: `GET {base_url}/api/v1/books/{isbn}`; `200` → `({"title","authors","publisher","year","description","cover_url"}, source)`; `400`/`404` → `None` (без повторов); сетевая ошибка/`5xx`/таймаут → повтор с экспоненциальным backoff (`asyncio.sleep`, инъекция для тестов) в пределах `max_attempts`, затем проброс последней ошибки. Метод `aclose()`. Проверка: юнит-тесты — успех (`source` из ответа), `400`/`404` → None, повтор после сбоя затем успех, все попытки упали → исключение.
- [x] 1.2 Удалить из `isbn.py` `fetch_metadata`, `_fetch_from_service`, `DEFAULT_METADATA_SERVICES` (оставить `extract_isbn`, `backoff`, импорт isbnlib для них). Обновить `tests/test_isbn.py`: убрать тесты `fetch_metadata`, оставить `extract_isbn`/`backoff`. Проверка: `pytest tests/test_isbn.py` зелёный.

## 2. Настройка

- [x] 2.1 `config.py`: поле `metadata_service_url: str` (обязательное) и `metadata_service_timeout: float = 120.0`; удалить `metadata_services` и property `metadata_services_tuple`. Проверка: юнит-тесты `tests/test_config.py` (новое поле читается из окружения, дефолт таймаута).

## 3. Конвейер

- [x] 3.1 `pipeline.py`: параметр `process_event` — `metadata_client` вместо `metadata_services`; вызов `await metadata_client.fetch_metadata(isbn_code, max_attempts=max_attempts)` (без `asyncio.to_thread`); `_build_metadata`/`_apply_metadata` читают чистые ключи (`title`, `authors`, `publisher`, `description`, `cover_url`), `year` int→str, `subjects=None`. Проверка: юнит-тесты `tests/test_pipeline.py` — обогащение новой книги, дообогащение placeholder, пропуск без ISBN (клиент не вызывается), «не найдено» → placeholder; фейковый клиент вместо мока isbnlib.

## 4. Провязка в main.py

- [x] 4.1 `main.py`: `run()` создаёт `MetadataClient(settings.metadata_service_url, timeout=settings.metadata_service_timeout)`, передаёт в `handle_converted_event` → `process_event` (параметр `metadata_client`), закрывает в `finally` (`aclose()`), как `cards_client`. Проверка: юнит-тесты `tests/test_main.py`, `tests/test_integration.py` (провязка клиента, закрытие).

## 5. Развёртывание

- [x] 5.1 `docker-compose.yml`: в сервис book-metadata добавить `METADATA_SERVICE_URL: ${METADATA_SERVICE_URL:-http://host.docker.internal:8025}`. Проверка: `docker compose config` валиден.

## 6. Интеграционная проверка

- [x] 6.1 Пересобрать образ book-metadata, применить, задеплоить. Проверка на живом стеке: книга, ранее не найденная isbnlib (Kayl «Познакомьтесь, JavaScript», ISBN 9785446118755), обогащается через REST-сервис (`source=llm`); обычные книги — `source=isbnlib`; каталог и страница «Без метаданных» работают; повторная обработка книги из «Без метаданных» подтягивает метаданные.

## Workflow follow-up

- После реализации и проверки — архивировать изменение (`openspec archive`) и синхронизировать дельта-спеку в основную (`openspec/specs/book-metadata/spec.md`).