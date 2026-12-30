# Proposal

## Why

В homelib есть данные о книгах (OpenSearch-каталог, карточки, метаданные, оригиналы в S3), но нет пользовательского интерфейса: библиографику и книги можно найти только через API. Нужен WEB UI для просмотра каталога, авторов, издательств и карточки книги с первой страницей.

## What Changes

- Новый микросервис **book-web**: SPA-фронтенд (React) + FastAPI JSON API в одном сервисе.
- Функции UI:
  1. Список книг с поиском по всем полям (название, автор, ISBN, издательство, год);
  2. Список авторов;
  3. Список издательств;
  4. Карточка книги с отображением первой страницы PDF (для не-PDF форматов — заглушка/обложка).
- Источники данных: поиск и списки — из индекса OpenSearch (коллекция book-catalog); карточка — OpenSearch + book-cards; первая страница — рендер PDF из S3 (PyMuPDF).
- Сервис не владеет данными — только читает OpenSearch, book-cards и S3.

## Capabilities

### New Capabilities

- `book-web`: WEB UI каталога книг — поиск книг, списки авторов и издательств, карточка книги с первой страницей PDF; JSON API и SPA-фронтенд.

### Modified Capabilities

<!-- Изменений в существующих возможностях нет: book-web только читает OpenSearch, book-cards и S3. -->

## Impact

- Новый подпроект `services/book-web/`: бэкенд (FastAPI), фронтенд (React, сборка node/vite), Dockerfile (multi-stage: сборка фронтенда → запуск), конфигурация.
- Зависимости: `opensearch-py` (поиск/агрегации), `httpx` (book-cards), `boto3` (S3), `pymupdf` (рендер PDF), `fastapi`, `uvicorn`, `pydantic-settings`; фронтенд — React + Vite (node для сборки).
- Внешние ресурсы: OpenSearch, S3/MinIO, book-cards (REST) — не разворачиваются.
