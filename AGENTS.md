# homelib

Библиотека электронных книг: загрузка из Telegram и через веб-интерфейс, поиск по названию и семантический поиск.

## Состояние репозитория

- 9 микросервисов в `services/`: telegram-book-ingest, book-cards, book-converter, book-metadata, book-indexer, book-search, book-catalog, book-web, book-rag. У каждого свой `.venv` с установленным pytest — тесты запускаются по сервису: `cd services/<name> && .venv/bin/python -m pytest -q`.
- `docker-compose.yml` — развёртывание сервисов и внешней инфраструктуры (PostgreSQL, MinIO/S3, RabbitMQ, OpenSearch, Jaeger); переменные окружения — в `.env` (в репозиторий не попадает).
- Git-репозиторий есть, `origin` → `https://github.com/malyshevig/homelib.git`.
- `openspec/specs/` — 10 основных спецификаций; все изменения заархивированы в `openspec/changes/archive/`.

## OpenSpec

- CLI: `openspec` 2.4.2 (`~/.local/bin/openspec`).
- Активных изменений нет; все 16 заархивированы (последнее — `2027-01-01-book-metadata-rest-lookup`).
- `openspec/config.yaml` валиден: `schema: spec-driven`, заполненный `context`, `rules: {}`, `operations.apply.guidance`. Игнорируемые CLI ключи (`profile`, `language`, `agent`) из него убраны, дубля `schema` нет.
- Проверки: `openspec context`, `openspec list`, `openspec list --specs`, `openspec validate --all`.

## Уже согласованные решения по telegram-book-ingest

Не пересматривать без явного запроса — детали в `openspec/specs/telegram-book-ingest/spec.md` и архивном изменении `2026-12-27-telegram-book-ingest`:

- Источник диалогов — папка чатов в Telegram (`TELEGRAM_FOLDER`): `GetDialogFiltersRequest()` → фильтр по названию → чаты через `iter_messages()`, состав папки перечитывается периодически.
- Курсор — timestamp последнего обработанного сообщения (`dialogs.cursor_message_at`), а не `message_id`; для нового диалога применяется окно `BACKFILL_DAYS`.
- PostgreSQL, MinIO/S3 и RabbitMQ — внешние ресурсы: сервис их не разворачивает, но идемпотентно создаёт бакет и объявляет exchange; миграции — отдельная команда `alembic upgrade head`.
- Несколько книг в одном сообщении разрешены: уникальность `(dialog_id, message_id, book_sha256)`.
- Файл больше `MAX_FILE_SIZE_MB` отсеивается по метаданным до скачивания, timestamp диалога при этом сдвигается.
- Публикация события: 10 попыток с backoff, затем статус ошибки, авария в логе и остановка сервиса.
- Метрики Prometheus отложены до второго релиза; открытый вопрос — политика хранения объектов S3.

## Открытые вопросы

- **book-metadata: что делать с книгами, для которых метаданные не найдены ни в одном источнике** — решено в `2027-01-01-book-metadata-rest-lookup`: book-metadata получает метаданные через локальный REST-сервис (isbnlib + LLM-агент с веб-поиском), который находит книги, не найденные isbnlib (пример: Kayl «Познакомьтесь, JavaScript», ISBN 9785446118755 — source=llm). Карточка без библиографии (`2027-01-01-book-metadata-fallback-card`) осталась fallback-вариантом для книг без ISBN. Ещё не решены: пометка «требует ручного ввода», источники с извлечением названия/авторов из самого Markdown, ISBNdb/другие регистры isbnlib.

## Конвенции

- Все ответы и артефакты OpenSpec — на русском языке.
- SOLID; код читаемый, с комментариями, методы небольшие по числу строк.
- Тесты для каждой новой функции; не добавлять зависимости без веской причины.
- Процесс — в `.opencode/instructions.md`: сначала спецификация, затем код; задачи из `tasks.md` строго по порядку, по одной; сценарии в формате GIVEN/WHEN/THEN.