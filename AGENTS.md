# homelib

Библиотека электронных книг: загрузка из Telegram и через веб-интерфейс, поиск по названию и семантический поиск.

## Состояние репозитория

- Прикладного кода нет: `main.py` — шаблон PyCharm, `pyproject.toml` объявляет `homelib` (Python `>=3.12`) без зависимостей.
- `.venv` существует, но пуст: `pytest` и другие пакеты не установлены. Тестового раннера в проекте пока нет — не выдумывай команды тестов.
- Git-репозиторий есть, `origin` → `https://github.com/malyshevig/homelib.git`.
- `openspec/specs/` и `openspec/changes/archive/` пусты: дельта-спеки ещё не синхронизированы в основные.

## OpenSpec

- CLI: `openspec` 2.4.2 (`~/.local/bin/openspec`).
- Активное изменение: `telegram-book-ingest` — планирование завершено, реализация не начата (0/14 задач). Артефакты: `openspec/changes/telegram-book-ingest/{proposal,design,tasks}.md` и `specs/telegram-book-ingest/spec.md`.
- `openspec/config.yaml` валиден: `schema: spec-driven`, заполненный `context`, `rules: {}`, `operations.apply.guidance`. Игнорируемые CLI ключи (`profile`, `language`, `agent`) из него убраны, дубля `schema` нет.
- Проверки: `openspec context`, `openspec list`, `openspec list --specs`, `openspec validate --all`.

## Уже согласованные решения по telegram-book-ingest

Не пересматривать без явного запроса — детали в `design.md`:

- Источник диалогов — папка чатов в Telegram (`TELEGRAM_FOLDER`): `GetDialogFiltersRequest()` → фильтр по названию → чаты через `iter_messages()`, состав папки перечитывается периодически.
- Курсор — timestamp последнего обработанного сообщения (`dialogs.cursor_message_at`), а не `message_id`; для нового диалога применяется окно `BACKFILL_DAYS`.
- PostgreSQL, MinIO/S3 и RabbitMQ — внешние ресурсы: сервис их не разворачивает, но идемпотентно создаёт бакет и объявляет exchange; миграции — отдельная команда `alembic upgrade head`.
- Несколько книг в одном сообщении разрешены: уникальность `(dialog_id, message_id, book_sha256)`.
- Файл больше `MAX_FILE_SIZE_MB` отсеивается по метаданным до скачивания, timestamp диалога при этом сдвигается.
- Публикация события: 10 попыток с backoff, затем статус ошибки, авария в логе и остановка сервиса.
- Метрики Prometheus отложены до второго релиза; открытый вопрос — политика хранения объектов S3.

## Открытые вопросы

- **book-metadata: что делать с книгами, для которых метаданные не найдены ни в одном источнике** (Open Library, wiki, Google Books)? Сейчас такая книга просто пропускается и не попадает в каталог (пример: Kayl «Познакомьтесь, JavaScript», ISBN 9785446118755 — нет в Open Library, wiki недоступен, Google Books отдал 429). Возможные направления: заводить карточку без библиографии (из данных Telegram: название из caption/имени файла); помечать книгу как «требует ручного ввода»; добавить источники с извлечением названия/авторов из самого Markdown; подключить ISBNdb/другие регистры isbnlib. Решение не принято.

## Конвенции

- Все ответы и артефакты OpenSpec — на русском языке.
- SOLID; код читаемый, с комментариями, методы небольшие по числу строк.
- Тесты для каждой новой функции; не добавлять зависимости без веской причины.
- Процесс — в `.opencode/instructions.md`: сначала спецификация, затем код; задачи из `tasks.md` строго по порядку, по одной; сценарии в формате GIVEN/WHEN/THEN.