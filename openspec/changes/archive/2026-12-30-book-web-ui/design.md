# Design

## Context

См. proposal.md — Why. Данные о книгах уже есть в системе: индекс OpenSearch `homelib` (book-catalog: title, authors, isbn, publisher, year), PostgreSQL book-metadata (полные библиографические данные: title, authors, isbn, publisher, year, description, cover_url), book-cards (s3_key оригинала, mime_type, description из сообщения Telegram) и оригиналы книг в S3 (`books/<sha256><ext>`). Фронтенда нет.

## Goals / Non-Goals

**Goals:**
- WEB UI: поиск книг, списки авторов и издательств, карточка книги с первой страницей PDF.
- Переиспользовать существующие источники данных, не дублируя хранение.

**Non-Goals:**
- Владение данными (book-web только читает).
- Рендер первой страницы для не-PDF форматов (только заглушка/обложка).
- Полнотекстовый поиск по тексту книги (только библиографические поля).

## Decisions

### 1. Размещение и стек

Подпроект `services/book-web/`: бэкенд (FastAPI, JSON API) + SPA-фронтенд (React + Vite). Dockerfile multi-stage: этап сборки фронтенда (node) → статика копируется в образ; этап запуска (python:3.12-slim) отдаёт API и статику. Один сервис, один порт (REST + SPA).

### 2. Источники данных (почему несколько)

- **Поиск книг** — OpenSearch (индекс `homelib`): качественный полнотекстовый поиск по всем полям, уже создан book-catalog.
- **Списки авторов и издательств + библиография карточки** — PostgreSQL book-metadata: чистый источник истины (у OpenSearch нет description/cover_url, а агрегации по text-полям дают токены, а не имена). book-web подключается к БД book-metadata только на чтение.
- **s3_key и mime_type оригинала** — book-cards REST (`GET /v1/books/{sha256}`): нужно для определения формата и ключа файла.
- **Первая страница** — S3 (оригинал `books/<sha256><ext>`) + PyMuPDF (рендер PDF в изображение).

Trade-off: book-web обращается к 4 источникам; каждый даёт то, в чём силён. Альтернатива (только OpenSearch) отклонена: нет description/cover_url и чистых агрегаций имён.

### 3. JSON API

- `GET /api/books?q=&limit=&offset=` — поиск/список книг (OpenSearch); пустой `q` — список без фильтра.
- `GET /api/authors?q=` — уникальные авторы (book-metadata); `q` — префикс-фильтр по первым символам имени (без пагинации).
- `GET /api/publishers?q=` — уникальные издательства (book-metadata); `q` — префикс-фильтр по первым символам названия (без пагинации).
- `GET /api/books/{sha256}` — карточка книги (book-metadata + book-cards).
- `GET /api/books/{sha256}/first-page` — изображение первой страницы (PNG/JPEG); для не-PDF — заглушка или обложка (redirect/placeholder).
- `GET /healthz`, `GET /readyz` — health.

### 4. Рендер первой страницы (PDF)

PyMuPDF (`fitz`): открыть PDF из S3 (стримом/во временный файл), отрендерить страницу 0 в pixmap, вернуть PNG. Только для `mime_type == application/pdf` (или расширение `.pdf`). Для прочих форматов — статичная заглушка или обложка (cover_url из book-metadata). Рендер тяжёлый — кэшировать результат в памяти (LRU) или не кэшировать в первой версии.

### 5. Конфигурация

`pydantic-settings`, из окружения: `OPENSEARCH_URL/USER/PASSWORD/INDEX/VERIFY_CERTS`, `BOOK_METADATA_DATABASE_URL` (PostgreSQL), `BOOK_CARDS_URL`, `S3_ENDPOINT_URL/BUCKET/ACCESS_KEY/SECRET_KEY`, `PORT` (дефолт 8087), `LOG_LEVEL`. Секреты не логируются.

### 6. Здоровье

liveness — без внешних проверок; readiness — OpenSearch (индекс доступен) и S3 (бакет). book-metadata БД и book-cards — по мере доступности (readiness не должен падать из-за них строго).

## Risks / Trade-offs

- [Много источников данных] → каждый отвечает за свой домен; ошибки изолированы (недоступность book-cards не ломает поиск).
- [Рендер PDF тяжелеет по памяти] → рендер по запросу, при необходимости LRU-кэш; для не-PDF — дешёвая заглушка.
- [Связь с БД book-metadata] → только чтение библиографии; схема стабильна.
- [Сборка фронтенда (node) усложняет образ] → multi-stage Dockerfile, в рантайме только статика.

## Migration Plan

1. Настроить доступы (OpenSearch, PostgreSQL book-metadata, book-cards, S3) и переменные окружения.
2. Собрать и развернуть book-web (multi-stage образ).
3. Проверка: поиск книги, списки авторов/издательств, карточка, первая страница PDF.
4. Откат: остановить контейнер; состояние отсутствует.

## Open Questions

- Кэшировать ли отрендерированные первые страницы (LRU/диск) — уточнить при нагрузке.

<!-- Решено: пагинация в списках авторов и издательств не нужна; вместо неё — поиск по первым символам (префикс-фильтр `q`). -->
