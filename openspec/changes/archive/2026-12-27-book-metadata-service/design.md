# Design

## Context

Мотивация — в `proposal.md` (Why). Конвейер homelib: `telegram-book-ingest` → `book-converter` (событие `book.converted` с ключом Markdown в S3) → этот сервис. Сервис извлекает ISBN из Markdown и обогащает книгу библиографическими данными из открытых веб-сервисов, сохраняя результат в свою базу PostgreSQL.

Ключевая особенность — выбор `isbnlib` (решение пользователя). Проверка isbnlib 3.10.14 выявила две особенности, учтённые ниже: зависимость от `pkg_resources` и ограничения частоты веб-сервисов метаданных.

## Goals / Non-Goals

**Goals:**
- Надёжно и идемпотентно извлекать ISBN из Markdown и получать по нему метаданные.
- Сохранять ISBN и метаданные в PostgreSQL в связке с SHA-256 книги.
- Устойчиво переживать временные сбои веб-сервисов (сеть, rate limit) и не терять сообщения.

**Non-Goals:**
- Публикация событий и изменение карточек `book-cards` (принято решение: результат только в БД сервиса).
- Извлечение ISBN из бинарных форматов (PDF/EPUB) — ISBN берётся из готового Markdown.
- Развёртывание RabbitMQ/S3/PostgreSQL — внешние ресурсы.

## Decisions

### 1. Размещение и стек: отдельный воркер + health

Новый подпроект `services/book-metadata/` со своим `pyproject.toml`, `src/book_metadata/`, `tests/`, `migrations/` и `Dockerfile`. Фоновый воркер (потребление RabbitMQ) + health-эндпоинты в том же процессе (образец `telegram-book-ingest`). Стек: **aio-pika** (RabbitMQ), **boto3** (чтение Markdown из S3), **isbnlib** (ISBN и метаданные), **SQLAlchemy 2.0 async + asyncpg + Alembic** (PostgreSQL), **FastAPI + uvicorn** (health), **pydantic-settings** (конфигурация).

### 2. isbnlib: извлечение и получение метаданных

- **Извлечение ISBN**: поиск в тексте Markdown шаблонов ISBN-13/ISBN-10 (регулярные выражения `isbnlib.RE_ISBN13` / `RE_ISBN10` или собственный шаблон), валидация и нормализация через `isbnlib.canonical`. Берётся первый корректный ISBN.
- **Метаданные**: `isbnlib.meta(isbn, service=...)` — данные из Google Books (`goob`) / Open Library (`openl`). Конкретный сервис и резерв настраиваются при реализации.
- **Особенность 1 — `pkg_resources`**: isbnlib 3.10.14 импортирует `pkg_resources` (setuptools ≥ 82 его больше не поставляет). Поэтому в зависимостях фиксируется совместимая версия `setuptools` (ниже 82), иначе isbnlib не запустится.
- **Особенность 2 — rate limit**: веб-сервисы отвечают `429` при частых запросах и могут возвращать бедные данные. Получение метаданных обёрнуто в повторы с backoff (см. решение 5).

### 3. Схема данных PostgreSQL

Отдельная база сервиса. Таблица `book_metadata`:

```
book_metadata(
  id            BIGSERIAL PK,
  sha256        TEXT NOT NULL UNIQUE,  -- идентификатор книги, ключ идемпотентности
  isbn          TEXT NOT NULL,         -- нормализованный ISBN-13
  markdown_key  TEXT,                  -- исходный Markdown в S3
  title         TEXT,
  authors       JSON,                  -- список авторов
  publisher     TEXT,
  year          TEXT,
  description   TEXT,
  cover_url     TEXT,
  subjects      JSON,
  source        TEXT,                  -- сервис-источник метаданных
  fetched_at    TIMESTAMPTZ NOT NULL,
  created_at    TIMESTAMPTZ NOT NULL
)
```

`UNIQUE(sha256)` обеспечивает идемпотентность: повторная обработка той же книги не создаёт дубликат. ISBN не уникален (разные файлы одной книги дают разные SHA-256).

### 4. Поток обработки

```
book.converted -> запись с sha256 уже есть? -> [да] ack, пропуск
                 -> [нет] download markdown_s3_key из S3
                 -> извлечь ISBN -> [нет] лог, ack, пропуск
                 -> isbnlib.meta(isbn) с повторами
                 -> [пусто/не найдено] лог, ack, пропуск
                 -> [данные] upsert в book_metadata -> ack
```

Обработка с manual ack. Идемпотентность — по наличию записи с данным `sha256`.

### 5. Ошибки и dead-letter очередь

- **ISBN отсутствует** — лог, ack (пропуск, повтор бессмысленен).
- **ISBN не найден в сервисах** (пустой ответ без ошибки) — лог, ack (пропуск).
- **Сбой сети / rate limit (429) / ошибка isbnlib** — повтор с backoff в пределах `MAX_ATTEMPTS` (счётчик `x-retry-count` в заголовках); после исчерпания — отправка в DLQ `book-metadata.dlq`.
- **Потеря соединения с RabbitMQ/S3/БД** — сообщение остаётся unacked и возвращается брокером после восстановления.

### 6. Конфигурация

`pydantic-settings`, всё из окружения: `RABBITMQ_URL`, `RABBITMQ_EXCHANGE` (дефолт `homelib.ingest`), `S3_ENDPOINT_URL`, `S3_BUCKET`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `DATABASE_URL`, `LOG_LEVEL`, `HEALTH_PORT` (дефолт 8083), `MAX_ATTEMPTS` (дефолт 5). Секреты не логируются.

### 7. Здоровье и готовность

liveness (`/healthz`) — без внешних проверок; readiness (`/readyz`) — проверка RabbitMQ, S3 и PostgreSQL. Эндпоинты в том же процессе (uvicorn на `HEALTH_PORT`).

## Risks / Trade-offs

- [isbnlib зависит от `pkg_resources`, удалённого в setuptools ≥ 82] → фиксация совместимой версии setuptools в зависимостях; при обновлении isbnlib пересмотреть.
- [Веб-сервисы метаданных ограничивают частоту (429) и дают бедные данные] → повторы с backoff и DLQ; сохранение доступных полей; при необходимости приоритет Open Library.
- [Зависимость от `book-converter`, ещё не реализованного] → этот сервис можно развернуть и тестировать с ручным событием `book.converted`; полный поток заработает после запуска `book-converter`.
- [Отсутствие записи при «ISBN не найден»] → книга не обогащена, но и мусорных записей нет; пропуск виден в логе.

## Migration Plan

1. Подготовить базу PostgreSQL сервиса и задать переменные окружения (RabbitMQ, S3, DATABASE_URL).
2. Применить миграции `alembic upgrade head`, собрать и развернуть сервис (образ включает фиксированный setuptools).
3. Проверить на тестовом событии `book.converted`: запись в `book_metadata` появилась, ISBN и метаданные сохранены.
4. Включить поток от реального `book-converter`. Откат: остановить контейнер; данные в БД сервиса не удалять.

## Open Questions

- Какой сервис метаданных предпочесть при расхождении (Open Library как более стабильный без квот или Google Books как более полный), и нужен ли резервный источник?