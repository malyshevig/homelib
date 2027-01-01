# Tasks

## 1. book-cards: поле filename

- [x] 1.1 Модель `BookCard.filename` (`Text`, nullable) + миграция Alembic `ADD COLUMN filename`. Проверка: `alembic upgrade head`/`downgrade -1` проходят; юнит-тест модели.
- [x] 1.2 Схемы `BookCardCreate`/`BookCardRead`/`BookCardUpdate` + `filename`; repository/app сохраняют и отдают его; обновление `filename` разрешено (для backfill). Проверка: API-тесты создания/чтения/обновления карточки с filename.

## 2. Backfill существующих книг

- [x] 2.1 Разовая команда: читает `(book_sha256, filename)` из `ingested_messages` (БД telegram-book-ingest) и обновляет `book_cards.filename` через book-cards API (или напрямую в БД миграции); идемпотентна. Проверка: на тестовых данных filename заполняется у существующих карточек; повторный запуск безопасен.

## 3. telegram-book-ingest: передача filename

- [x] 3.1 `_ensure_card`/клиент book-cards передаёт `candidate.filename` при создании карточки. Проверка: юнит-тест — карточка создаётся с filename.

## 4. book-metadata: filename и description в meta_ready

- [x] 4.1 `BookMetaReadyEvent` + поля `filename`, `description` (из `ConvertedBookEvent`); `pipeline`/`main` прокладывают их (для карточки без библиографии `description` = caption). Проверка: юнит-тест публикации meta_ready с filename/description.

## 5. book-catalog: индекс filename/description

- [x] 5.1 `MetaReadyEvent.from_json` + `filename`, `description` (через `.get`); `_build_document` включает их; маппинг индекса — text-поля. Проверка: юнит-тест разбора + сборки документа; индекс содержит поля.

## 6. book-web: поиск по полям (логическое И)

- [x] 6.1 `search.py`: `build_search_body` собирает `bool.must` из match-клауз по непустым полям (title, author, publisher, year, isbn, filename, description); пустой запрос — `match_all`. Проверка: юнит-тест сборки тела запроса (одно поле / несколько / пусто).
- [x] 6.2 `/api/books` принимает параметры полей (`title`, `author`, `publisher`, `year`, `isbn`, `filename`, `description`); старый `q` сохранён. Проверка: API-тест фильтрации по нескольким полям.

## 7. book-web: скачивание

- [x] 7.1 `GET /api/books/{sha256}/download`: карточка из book-cards (s3_key, mime_type, filename) → стрим оригинала из S3 (chunks, `to_thread`) с `Content-Disposition: attachment; filename=...` (filename из карточки, иначе из s3_key). Проверка: API-тест со фейковым S3 — отдаётся файл с верным именем; 404 для неизвестной книги.

## 8. book-web: карточка и список без метаданных

- [x] 8.1 `/api/books/{sha256}` дополняется данными файла (filename, size_bytes, mime_type из book-cards). Проверка: API-тест.
- [x] 8.2 `/api/books/without-metadata` дополняется `filename` и `description` из book-cards. Проверка: API-тест.

## 9. book-web фронтенд: швейцарская сетка

- [x] 9.1 Стили editorial-минимализм (CSS Grid, гротеск, чёрно-белая палитра + красный акцент, типографическая иерархия) — общий `styles.css`/CSS-модули вместо разрозненных inline-стилей. Проверка: сборка проходит, сетка адаптивна.
- [x] 9.2 Грид-каталог (`BooksPage`): карточки книг (превью/название/авторы/бейджи + имя файла/размер/MIME/дата), панель поиска по полям (Название/Автор/Издательство/Год/ISBN/Имя файла/Описание) с кнопкой «Найти» (логическое И), кнопка «Скачать». Проверка: рендер грида, поиск по полям, скачивание по клику.
- [x] 9.3 Страница «Без метаданных» (`NoMetadataPage`): все поля файла (sha256, имя файла, размер, MIME, description/caption, дата, has_markdown) + кнопка «Скачать». Проверка: рендер всех полей, скачивание.
- [x] 9.4 Карточка книги (`BookCardPage`): библиография + имя файла/размер/MIME + кнопка «Скачать». Проверка: рендер, скачивание.
- [x] 9.5 `api.js`: функции поиска по полям и скачивания. Проверка: функции обращаются к верным эндпоинтам.

## 10. Дополнительные требования (дата, сортировка, семантический поиск)

- [x] 10.1 Дефект репроцессинга: события `book.converted`/`book.ingested` от book-web должны содержать `filename` из карточки (иначе book-catalog затирает имя файла в индексе). `publish_converted` + `filename`; endpoint репроцессинга передаёт `card.filename`. Проверка: юнит-тесты публикации с filename.
- [x] 10.2 `cards_client.list_books`: выбирать все карточки (пагинация `limit=500`), а не первые 50 — иначе «Без метаданных» и дата получения видят лишь часть книг. Проверка: юнит-тест пагинации.
- [x] 10.3 `/api/books`: дополнять результаты полем `created_at` (дата получения) из book-cards по `sha256`; при недоступности book-cards — без даты (не 5xx). Проверка: API-тест дополнения.
- [x] 10.4 Фронтенд `BooksPage`: колонка «Дата получения» + сортировка по всем столбцам (клик по заголовку, чередование возр./убыв.). Проверка: сборка проходит, сортировка работает.
- [x] 10.5 Фронтенд `App.jsx`: вкладка «Поиск по смыслу» (NavLink + Route на `SemanticSearchPage`) — страница есть, но не подключена к навигации. Проверка: вкладка видна и открывает страницу.

## 11. Интеграционная проверка

- [x] 11.1 Пересобрать образы (book-cards, telegram-book-ingest, book-metadata, book-catalog, book-web), применить миграции, выполнить backfill, задеплоить. Проверка: поиск по полям (И) работает; имя файла видно в каталоге/«Без метаданных»/карточке; скачивание отдаёт оригинал с именем файла; новые книги получают filename в индексе; дата получения и сортировка работают; вкладка семантического поиска доступна.

## Workflow follow-up

- После реализации и проверки — архивировать изменение (`openspec archive`) и синхронизировать дельта-спеки в основные (`openspec/specs/{book-cards,book-metadata,book-catalog,book-web}/spec.md`).