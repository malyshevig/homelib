# Proposal

## Why

book-rag генерирует ответы через LLM (Qwen), но поток RAG не наблюдаем: не видно трасс запросов (вопрос, найденный контекст, генерация, токены, задержки, ошибки). На `chuk:3000` развёрнут Langfuse — платформа LLM-observability, которую стоит подключить для трассировки.

## What Changes

- Интеграция Langfuse-трассировки в book-rag: RAG-поток (вопрос → ретрив чанков через book-search → генерация Qwen → ответ + источники) отправляется в Langfuse как трейс через LangChain `CallbackHandler`.
- Конфигурация book-rag: `LANGFUSE_HOST` (дефолт `http://chuk:3000`), `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`.
- Трассировка best-effort: при недоступности Langfuse сервис не ломается (ответы выдаются как прежде, трассы просто не отправляются).
- Переменные Langfuse в docker-compose (основной и full) и `.env.example`.

## Capabilities

### New Capabilities

<!-- Новых возможностей нет: наблюдаемость добавляется к существующей book-rag. -->

### Modified Capabilities

- `book-rag`: добавление требования наблюдаемости — трассировка RAG-потока (вопрос, ретрив, генерация, источники) в Langfuse по best-effort принципу.

## Impact

- `services/book-rag/`: зависимость `langfuse`, конфиг (`LANGFUSE_HOST/PUBLIC_KEY/SECRET_KEY`), `CallbackHandler` в RAG-цепочке, тесты.
- `docker-compose.yml`, `docker-compose.full.yml`, `.env.example`: переменные `LANGFUSE_*`.
- Внешний ресурс: Langfuse (`chuk:3000`) — не разворачивается.
