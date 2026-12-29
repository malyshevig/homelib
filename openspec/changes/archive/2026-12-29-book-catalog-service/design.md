# Design

## Context

См. proposal.md — Why. Конвейер homelib: `telegram-book-ingest` → `book-converter` → `book-metadata` (публикует `book.meta_ready` с библиографическими данными) → этот сервис. book-catalog — каталожный поиск (структурный/полнотекстовый) по библиографическим полям, в дополнение к семантическому поиску по чанкам (book-search/Qdrant).

Внешние сервисы (не разворачиваются сервисом):
- **OpenSearch**: `https://localhost:9200`, HTTPS с авторизацией (пользователь из окружения). Индекс каталога создаётся сервисом.
- **RabbitMQ**: exchange `homelib.ingest`, событие `book.meta_ready` (производитель — book-metadata).

Библиографические данные производит book-metadata: в его БД (`BookMetadata`) есть `title`, `authors`, `isbn`, `publisher`, `year`, но в событие `book.meta_ready` сейчас не входят `publisher` и `year` — их придётся добавить (изменение контракта).

## Goals / Non-Goals

**Goals:**
- Надёжно и идемпотентно индексировать библиографические метаданные книг в OpenSearch.
- Отдавать REST-поиск по названию, автору, ISBN, издательству и году.
- Не терять сообщения при сбоях инфраструктуры.

**Non-Goals:**
- Развёртывание OpenSearch и RabbitMQ — внешние ресурсы.
- Семантический (векторный) поиск по чанкам — это book-search/Qdrant.
- Полнотекстовый поиск по тексту книги (Markdown) — только библиографические поля.
- Ренжирование/агрегации сверх простого поиска по полям.

## Decisions

### 1. Размещение и стек

Подпроект `services/book-catalog/` с `pyproject.toml`, `src/book_catalog/`, `tests/`, `Dockerfile`. Один процесс совмещает фонового воркера (потребление RabbitMQ) и REST-сервер (поиск + health). Стек: **aio-pika** (RabbitMQ), **opensearch-py** (официальный клиент; синхронный — вызовы обёрнуты в `asyncio.to_thread`, тот же приём, что для boto3 в book-indexer, поскольку у opensearch-py нет async-клиента), **FastAPI+uvicorn** (REST и health), **pydantic-settings** (конфигурация).

### 2. Изменение контракта `book.meta_ready` (book-metadata)

`BookMetaReadyEvent` дополняется полями `publisher: str | None` и `year: str | None`; они включаются в `to_json` и заполняются из записи `BookMetadata` (`metadata.publisher`, `metadata.year`) в `_to_meta_ready_event`. `EVENT_VERSION` остаётся 1: добавление полей — обратимое расширение (потребители игнорируют неизвестные поля, версию событие не проверяет). Альтернатива — чтение book-catalog из чужой БД отклонена (связанность сервисов).

### 3. Индекс OpenSearch и маппинг

Индекс по умолчанию `homelib` (настраивается `OPENSEARCH_INDEX`; роль пользователя OpenSearch в текущей инфраструктуре привязана ровно к индексу `homelib`). Маппинг:
- `sha256` — `keyword` (и одновременно `_id` документа);
- `title`, `authors`, `publisher` — `text` (анализ, поиск по совпадению/части);
- `isbn`, `year` — `keyword` (точное совпадение);
- `markdown_s3_key` — `keyword` (ссылка на книгу).

Индекс создаётся идемпотентно при старте (`indices.exists` → `indices.create` с маппингом). Документ книги: `_id = sha256` — повторная индексация той же книги заменяет документ (дедупликация без дубликатов).

### 4. Поиск

`POST /search` с телом `{title?, author?, isbn?, publisher?, year?, limit?}` (все поля необязательны, `limit` по умолчанию 20, максимум 100). Сервис строит `bool`-запрос с `must`-клаузами только по указанным полям (семантика AND): `title`/`author`/`publisher` — `match`, `isbn`/`year` — `term`. Ответ — список книг `{sha256, title, authors, isbn, publisher, year, markdown_s3_key}`. Пустой результат — пустой список (не ошибка). GET-вариант и свободнотекстовый `q` — возможное будущее расширение.

### 5. Поток обработки и ошибки

```
book.meta_ready -> индексация документа в OpenSearch (_id=sha256) -> ack
```

Manual ack. Сбои OpenSearch/RabbitMQ — повторы с backoff в пределах `MAX_ATTEMPTS`; после исчерпания — `reject(requeue=False)` в DLQ `book-catalog.dlq`. Потеря соединения — сообщение остаётся unacked и возвращается брокером. (Тот же паттерн, что в book-indexer/book-metadata.)

### 6. Конфигурация

`pydantic-settings`, всё из окружения: `OPENSEARCH_URL`, `OPENSEARCH_USER`, `OPENSEARCH_PASSWORD`, `OPENSEARCH_INDEX` (дефолт `homelib`), `OPENSEARCH_VERIFY_CERTS` (дефолт `false` — self-signed в dev; для продакшена — `true` + CA), `RABBITMQ_URL`, `RABBITMQ_EXCHANGE` (дефолт `homelib.ingest`), `PORT` (дефолт 8086 — health-порты 8082–8085 заняты), `LOG_LEVEL`, `MAX_ATTEMPTS` (дефолт 5). Секреты не логируются.

### 7. Здоровье и готовность

liveness (`/healthz`) — без внешних проверок; readiness (`/readyz`) — проверка RabbitMQ (соединение открыто) и OpenSearch. Проверка OpenSearch — разрешённой сервисному пользователю операцией `indices.exists` (а не `ping`/`GET /` или `cluster:health`: у сервисного юзера нет cluster-monitor прав, а права на индекс есть). Эндпоинты в том же процессе, что и `/search`.

## Risks / Trade-offs

- [Права сервисного пользователя OpenSearch] → нужны права на индексы (create/write/search) для индекса каталога; `cluster:monitor` не требуется. Без прав запуск/индексация падают с понятной ошибкой.
- [Self-signed HTTPS OpenSearch] → `OPENSEARCH_VERIFY_CERTS=false` по умолчанию для dev; для продакшена — `true` и CA-сертификат.
- [Порядок развёртывания] → book-metadata должен публиковать `publisher`/`year` до того, как book-catalog будет искать по этим полям; иначе поиск по издательству/году пуст. Развёртывание: сначала book-metadata, затем book-catalog.
- [Поиск по text-полям — приближение к точному] → `match` по text-полям даёт частичное совпадение; точное совпадение по ISBN/году через `keyword`+`term`.

## Migration Plan

1. Выдать пользователю OpenSearch роль с правами на индекс каталога (create/write/search/delete по индексу `homelib`).
2. Развернуть book-metadata (событие `book.meta_ready` теперь содержит `publisher`/`year`).
3. Развернуть book-catalog (создаёт индекс, потребляет события, отдаёт поиск).
4. Проверка: проиндексировать книгу (событие `book.meta_ready`) → найти через `POST /search` по названию/автору/ISBN/издательству/году.
5. Откат: остановить book-catalog; индекс не удалять.

## Open Questions

- Точная форма поисвого API (пополевые фильтры vs свободный текст `q`) — предложены пополевые фильтры; подтвердить.
- Дефолтный `limit` поиска — уточнить при необходимости (имя индекса `homelib` согласовано: роль OpenSearch привязана к нему).
