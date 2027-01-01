# Design

## Context

См. proposal.md — Why. Сейчас book-metadata получает метаданные через
`isbn.fetch_metadata` (цепочка `isbnlib.meta` по сервисам openl → wiki → goob,
повторы с backoff). Появился локальный REST-сервис `localhost:8025`
(`GET /api/v1/books/{isbn}`), который сам пробует isbnlib, затем LLM-агент с
веб-поиском, и возвращает `BookInfo`: `isbn`, `title`, `authors` (массив),
`publisher`, `year` (int), `description`, `cover_url`, `language`, `source`
(`isbnlib` | `llm`). Ошибки: `400` — некорректный ISBN, `404` — не найден.

Ограничения: из контейнера хост доступен как `host.docker.internal` (`extra_hosts`
уже настроен у сервисов); `isbnlib` остаётся зависимостью для `extract_isbn`
(regex/валидация контрольной суммы ISBN из Markdown).

## Goals / Non-Goals

**Goals:**
- Заменить источник метаданных с цепочки isbnlib-сервисов на REST-сервис.
- Сохранить контракт события `book.meta_ready` и поведение конвейера
  (идемпотентность, placeholder-карточки, DLQ-логика).
- Сохранить извлечение ISBN из Markdown на isbnlib.

**Non-Goals:**
- Не разворачивать REST-сервис (внешняя зависимость, как book-cards).
- Не менять схему таблицы `book_metadata` и контракт `book.meta_ready`.
- Не сохранять новое поле `language` из ответа (вне текущего модели; можно
  добавить отдельным изменением).

## Decisions

### 1. Асинхронный клиент на `httpx.AsyncClient` (класс `MetadataClient`)

Вместо синхронного `isbn.fetch_metadata` (вызывался через `asyncio.to_thread`) —
асинхронный клиент, согласованный с `BookCardsClient` (тот же `httpx`).
`process_event` уже асинхронный, поэтому `await client.fetch_metadata(...)` без
`to_thread`. Альтернатива (синхронный httpx + `to_thread`) отклонена: Consistency
с существующим `cards_client` и отсутствие лишнего переключения контекста.

### 2. Возврат `(meta_dict, source)` — та же форма, что у `isbn.fetch_metadata`

`meta_dict` — словарь с чистыми ключами ответа REST: `title`, `authors`,
`publisher`, `year`, `description`, `cover_url`. `source` — из ответа
(`isbnlib` | `llm`). Альтернатива (возвращать isbnlib-ключи `Title`/`Authors`)
отклонена: маппинг REST-полей в ключи isbnlib — искажённый адаптер; чище
привести к полям ответа один раз в клиенте.

### 3. Маппинг в `BookMetadata` правится в `_build_metadata`/`_apply_metadata`

Читают чистые ключи (`title`, `authors`, …). `year` — int из ответа, приводится к
строки (`str(year) if year is not None else None`). `subjects` — REST-сервис не
возвращает, поэтому `None`.

### 4. Обработка ответов REST-сервиса

- `200` → `(meta_dict, source)`.
- `400`/`404` → `None` (пропуск без повторов — как раньше «ISBN не найден»).
- сетевая ошибка / `5xx` / таймаут → повтор в пределах `max_attempts` с
  экспоненциальным backoff (`asyncio.sleep`, инъекция для тестов).
- Таймаут запроса щедрый (LLM-fallback медленный): отдельная настройка
  `metadata_service_timeout` (по умолчанию ~120 с).

### 5. Настройка `METADATA_SERVICE_URL` вместо `METADATA_SERVICES`

`config.py`: поле `metadata_service_url: str` (обязательное, как `book_cards_url`)
и `metadata_service_timeout: float`. Цепочка `metadata_services` и её property
удаляются (REST-сервис сам делает fallback). `docker-compose.yml`:
`METADATA_SERVICE_URL: ${METADATA_SERVICE_URL:-http://host.docker.internal:8025}`.

### 6. Провязка в `main.py`

`run()` создаёт `MetadataClient(settings.metadata_service_url, timeout=...)`,
передаёт его в `handle_converted_event` → `process_event` (параметр
`metadata_client` вместо `metadata_services`), закрывает клиент в `finally`
(`aclose()`), как `cards_client`.

## Risks / Trade-offs

- **REST-сервис — новая внешняя зависимость.** Недоступность → повторы и DLQ
  (уже покрыто существующей логикой ретраев). Не блокируем старт проверкой
  доступности (как book-cards) — сервис к нему подключается лениво при обработке.
- **LLM-fallback медленный** (десятки секунд) → нужен щедрый таймаут и учёт в
  ретраях; иначе долгие обработки задерживают очередь.
- **`source` меняет набор значений** (`openl`/`wiki`/`goob` → `isbnlib`/`llm`).
  На существующие записи не влияет (история сохраняется); новые записи получают
  новые значения. На потребителя `book.meta_ready` `source` не влияет на разбор.