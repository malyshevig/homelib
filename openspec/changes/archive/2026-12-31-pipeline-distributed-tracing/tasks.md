# Tasks

## 1. Фундамент: зависимости и конфигурация трассировки

- [x] 1.1 Добавить зависимости OpenTelemetry (`opentelemetry-api`, `opentelemetry-sdk`, `opentelemetry-exporter-otlp-proto-http`) в `pyproject.toml` пяти сервисов (telegram-book-ingest, book-converter, book-metadata, book-indexer, book-catalog). Проверка: установка зависимостей проходит в каждом сервисе (`uv sync` / `.venv/bin/pip install -e .`), импорты `opentelemetry.trace` доступны.
- [x] 1.2 Добавить в `config.py` пяти сервисов настройки `TRACING_ENDPOINT` (дефолт `http://localhost:4318/v1/traces`) и `TRACING_ENABLED` (дефолт `true`). Проверка: юнит-тест каждого сервиса загружает настройки и дефолты.
- [x] 1.3 Добавить `TRACING_ENDPOINT`/`TRACING_ENABLED` в `.env.example` и в `docker-compose.yml`/`docker-compose.full.yml` (для сервисов в Docker — `TRACING_ENDPOINT=http://host.docker.internal:4318/v1/traces` и `extra_hosts: host.docker.internal:host-gateway`). Проверка: `docker compose config` валиден.

## 2. Модуль tracing.py: настройка и распространение контекста

- [x] 2.1 Реализовать `tracing.py` в book-converter (эталон): `setup_tracing(service_name, endpoint, enabled)` — `TracerProvider` + `BatchSpanProcessor` + `OTLPSpanExporter`, при `enabled=false` — no-op провайдер; `inject_trace_headers(headers)` — внедрение текущего контекста (`propagate.inject`); `extract_context(headers)` — извлечение контекста (`propagate.extract`) с нормализацией ключей заголовков. Проверка: юнит-тесты — настройка создаёт провайдер; при выключении провайдер no-op; `inject` добавляет `traceparent`; `extract` восстанавливает контекст.
- [x] 2.2 Тиражировать `tracing.py` в telegram-book-ingest, book-metadata, book-indexer, book-catalog (с именем сервиса в `Resource`). Проверка: юнит-тесты модуля проходят в каждом из четырёх сервисов.

## 3. Провка трасс: корневая и консьюмерские спаны

- [x] 3.1 telegram-book-ingest: настройка `TracerProvider` в `main.py` при старте; корневой спан на книгу (атрибуты `sha256`, `dialog_id`, `message_id`); внедрение контекста в заголовки публикуемого события (`publisher.py`/`AioPikaSender`). Проверка: тесты — корневой спан создаётся на книгу; в заголовках события присутствует `traceparent`.
- [x] 3.2 book-converter и book-metadata: настройка `TracerProvider` в `main.py`; консьюмерский спан в `on_message` (извлечение контекста из `message.headers`, `SpanKind.CONSUMER`, атрибут `sha256`) вокруг обработки; внедрение контекста в заголовки публикуемого события. Проверка: тесты — консьюмерский спан является потомком извлечённого контекста; в заголовках публикуемого события есть `traceparent`.
- [x] 3.3 book-indexer и book-catalog: настройка `TracerProvider` в `main.py`; консьюмерский спан в `on_message` (извлечение контекста, `SpanKind.CONSUMER`, атрибут `sha256`) вокруг обработки. Проверка: тесты — консьюмерский спан является потомком извлечённого контекста и содержит `sha256`.

## 4. Интеграционная проверка

- [x] 4.1 Сквозной прогон с запущенным Jaeger (localhost): книга проходит весь конвейер → в Jaeger одна трасса на книгу (единый `trace_id`) со спанами всех пяти сервисов и атрибутом `sha256`; при остановленном Jaeger конвейер отрабатывает как обычно (best-effort). Проверка: сквозной прогон и осмотр трассы в Jaeger (UI `localhost:16686`).

## Workflow follow-up

- После проверки и подтверждения пользователя заархивировать изменение `pipeline-distributed-tracing` (синхронизировать delta-спеку `pipeline-tracing` в основную спецификацию).