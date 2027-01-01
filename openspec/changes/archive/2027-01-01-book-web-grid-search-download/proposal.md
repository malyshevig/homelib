# Proposal

## Why

Каталог книг (book-web) сейчас — плоский список с одним полем полнотекстового поиска. Пользователю неудобно искать книги по конкретным полям и скачивать их. Кроме того, **имя исходного файла нигде не сохраняется** (в `book_cards` нет поля, `s3_key` = `books/<sha256><ext>` хранит только расширение), поэтому карточка не говорит, что это за файл, и скачивание не может дать человеку понятное имя.

Задача: привести каталог к editorial-минимализму (швейцарская сетка), сделать грид-каталог с поиском по отдельным полям (логическое И), сохранять и показывать имя исходного файла, добавить скачивание оригинала.

## What Changes

- **book-cards**: новое поле `filename` (имя исходного файла) в модели, миграции и REST API (`BookCardCreate`/`BookCardRead`). Заполняется при создании карточки.
- **telegram-book-ingest**: передаёт `filename` книги при создании карточки (поле уже есть в `book.ingested`-событии и в `candidate.filename`).
- **book-metadata**: событие `book.meta_ready` дополняется полями `filename` и `description` (caption из сообщения Telegram; проброс из `book.converted`, где они уже есть после изменения book-conversion). Для карточки без библиографии `description` = caption.
- **book-catalog**: индекс OpenSearch `homelib` дополняется полями `filename` и `description` (разбор из `book.meta_ready` + маппинг) — поиск по имени файла и описанию.
- **book-web**:
  - поиск по отдельным полям с логическим И: `title`, `author`, `publisher`, `year`, `isbn`, `filename`, `description` (новый формат параметров `/api/books`);
  - эндпоинт скачивания `GET /api/books/{sha256}/download` — стрим оригинала из S3 с `Content-Disposition` (имя файла, если есть, иначе из `s3_key`);
  - карточка книги дополняется именем файла, размером и MIME-типом (склейка book_metadata + book-cards);
  - **фронтенд в стиле editorial-минимализм (швейцарская сетка)**: грид-каталог карточек, панель поиска по полям (И); **кнопка скачивания — в трёх местах: грид-каталог («Список книг»), список «Без метаданных» и просмотр карточки книги**; **все поля книги выводятся в грид-каталоге и на странице «Без метаданных»** (в каталоге — библиографические поля + имя файла/размер/MIME/дата; на «Без метаданных» — все поля файла: sha256, имя файла, размер, MIME, description/caption, дата, has_markdown).

## Capabilities

### New Capabilities

(нет)

### Modified Capabilities

- `book-cards`: карточка книги содержит имя исходного файла (`filename`).
- `book-metadata`: событие `book.meta_ready` содержит `filename`.
- `book-catalog`: индекс OpenSearch содержит и индексирует `filename`.
- `book-web`: поиск по отдельным полям (логическое И, включая `filename`), скачивание оригинала, имя файла в карточке книги; фронтенд — швейцарская сетка.

## Impact

- **Код**: `services/book-cards` (models, schemas, миграция, repository/app), `services/telegram-book-ingest` (pipeline — передача filename), `services/book-metadata` (events, pipeline, main), `services/book-catalog` (events, pipeline, индекс-маппинг), `services/book-web` (search.py, api.py, frontend).
- **Схема БД**: миграция `book_cards.filename` (отдельная команда `alembic upgrade head`).
- **Контракты событий**: `book.meta_ready` (+`filename` — опционально, аддитивно). `book.converted` уже содержит `filename` (измен book-conversion).
- **Индекс OpenSearch**: поле `filename` (dynamic mapping или явный маппинг).
- **Backfill существующих книг**: имена файлов уже импортированных книг **не утеряны** — они сохранены в БД telegram-book-ingest (`ingested_messages.filename`, ключ `book_sha256`). Разовая миграция заполнит `book_cards.filename` по этой таблице, так что имя файла появится и в карточке, и в индексе, и в скачивании у всех книг. Для этого `BookCardUpdate` в book-cards дополняется полем `filename` (или добавляется служебный путь обновления).
- **Совместимость**: новые поля опциональны и аддитивны; старые потребители событий игнорируют `filename`.