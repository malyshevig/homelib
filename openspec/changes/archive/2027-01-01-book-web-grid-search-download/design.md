# Design

## Context

См. proposal.md — Why. Текущее состояние, важное для дизайна:

- `book_cards`: нет поля `filename`; `s3_key = books/<sha256><ext>` (только расширение). Имена файлов уже импортированных книг лежат в БД telegram-book-ingest: `ingested_messages.filename` (ключ `book_sha256`).
- Цепочка событий: `book.ingested` (caption, filename) → book-converter → `book.converted` (caption, filename — проброс уже реализован) → book-metadata → `book.meta_ready` (сейчас без filename/description) → book-catalog → индекс OpenSearch `homelib` (поля: sha256, isbn, markdown_s3_key, title, authors, publisher, year).
- book-web: `/api/books?q=` — один `multi_match` по `[title, authors, isbn, publisher, year]`; S3-клиент есть (`first_page.py`); фронтенд — React SPA с inline-стилями.
- book-metadata уже имеет `cards_client` (book-cards) для fallback-названия.

## Goals / Non-Goals

**Goals:**
- Имя файла и description (caption) — в карточке, в индексе (поиск), в скачивании; backfill для существующих книг.
- Поиск по отдельным полям с логическим И (title, author, publisher, year, isbn, filename).
- Скачивание оригинала из S3 с понятным именем файла.
- Фронтенд в стиле швейцарской сетки; все поля в грид-каталоге и на «Без метаданных»; кнопка скачивания в трёх местах.

**Non-Goals:**
- Семантический (векторный) поиск по новым полям — только полнотекстовый/фильтры OpenSearch.
- Изменение формата хранения оригиналов в S3.
- Переимпортовка старых книг (backfill берёт имена из БД telegram-book-ingest, без обращения к Telegram).

## Decisions

### 1. Хранение filename в book-cards + backfill из ingested_messages

**Решение**: поле `filename` в модели `BookCard`, миграция `ALTER TABLE book_cards ADD COLUMN filename TEXT`. Заполняется при создании карточки (telegram-book-ingest передаёт `candidate.filename`). Для существующих книг — разовая backfill-команда: читает `(book_sha256, filename)` из `ingested_messages` (БД telegram-book-ingest) и обновляет `book_cards.filename` (через book-cards API или напрямую в БД миграции).

**Почему**: имена уже сохранены в `ingested_messages` — не нужно обращаться к Telegram; backfill покрывает все существующие книги.

**Альтернатива**: не сохранять filename (только выводить из s3_key) — отклонено (s3_key не содержит имя файла).

### 2. Проброс filename и description в индекс через meta_ready

**Решение**: `book.meta_ready` дополняется полями `filename` и `description`. Источник — `book.converted` (где они уже есть): book-metadata кладёт их в `BookMetaReadyEvent`; для карточки без библиографии `description` = caption. book-catalog разбирает оба поля и добавляет в документ OpenSearch + маппинг (`filename` — text/keyword для поиска, `description` — text).

**Почему**: индекс строится из `meta_ready` — это единственный путь добавить поля в OpenSearch без нового источника у book-catalog.

**Альтернатива**: book-catalog сам запрашивает book-cards по sha256 — отклонено (новая зависимость book-catalog→book-cards; данные уже доступны в событии).

### 3. Поиск по полям с логическим И — bool/must в OpenSearch

**Решение**: `/api/books` принимает отдельные параметры (`title`, `author`, `publisher`, `year`, `isbn`, `filename`, `description`). `build_search_body` собирает `bool.must` из `match`-клауз по каждому непустому полю (логическое И); при всех пустых — `match_all`. Старый параметр `q` (multi_match по всем полям) сохраняется для совместимости.

**Почему**: OpenSearch `bool.must` даёт точную семантику И; переиспользует существующий индекс.

### 4. Скачивание — стрим оригинала из S3 через book-web

**Решение**: `GET /api/books/{sha256}/download` — book-web берёт карточку (book-cards: `s3_key`, `mime_type`, `filename`), стримит объект из S3 в ответ с `Content-Disposition: attachment; filename="..."`. Имя файла: `filename` из карточки, иначе имя из `s3_key` (`<sha256><ext>`), иначе `<sha256>`. MIME — из карточки. Тяжёлое чтение S3 — в потоке (`asyncio.to_thread`), стриминг chunks чтобы не держать весь файл в памяти.

**Почему**: book-web уже имеет S3-клиент и доступ к карточкам; presigned-ссылки не нужны (файлы приватные, единая точка доступа).

### 5. Фронтенд — швейцарская сетка (editorial minimalism)

**Решение**: CSS Grid + строгая типографическая иерархия. Палитра: белый/чёрный + один акцент (красный). Шрифт — гротеск (Helvetica/Neue Haas/system sans). Грид карточек: адаптивная сетка (`repeat(auto-fill, minmax(...))`), карточка — обложка/превью + название + авторы + бейджи (год, формат) + кнопка скачивания. Панель поиска — строки полей (Название/Автор/Издательство/Год/ISBN/Имя файла) с кнопкой «Найти»; значения объединяются через И. Единые стили — через CSS-модули/один `styles.css` (вместо разрозненных inline-стилей).

**Почему**: швейцарский стиль — сетка, чистая типографика, минимум декора; соответствует запросу.

### 6. Все поля в грид-каталоге и на «Без метаданных»; скачивание в трёх местах

**Решение**: карточка грид-каталога показывает библиографические поля + имя файла/размер/MIME/дату. Страница «Без метаданных» — все поля файла (sha256, имя файла, размер, MIME, description/caption, дата, has_markdown). Кнопка «Скачать» — в карточке грид-каталога, в строке «Без метаданных» и в просмотре карточки книги (`BookCardPage`).

## Risks / Trade-offs

- [Backfill читает БД telegram-book-ingest из миграции book-cards] → разовая команда с явным URL обеих БД; идемпотентна (UPDATE по sha256), повторяемый запуск безопасен.
- [Стриминг больших файлов через book-web] → chunks + `to_thread`; book-web не кэширует файл целиком. Для очень больших файлов — нагрузка на book-web (приемлемо для личной библиотеки).
- [Поиск по filename/description требует переиндексации старых книг] → meta_ready с новыми полями публикуется при обогащении/репроцессинге; старые документы в индексе не имеют filename/description, пока не переиндексированы. Митигция: репроцессинг книг (кнопка) или переиндексация.
- [Швейцарский стиль — субъективен] → итерации по скриншотам; базовая сетка/типографика фиксированы.

## Migration Plan

1. Миграция book-cards: `book_cards.filename` (аддитивно, безопасно).
2. Backfill: заполнение `book_cards.filename` из `ingested_messages` (разовая команда).
3. Деплой book-metadata, book-catalog (новые поля meta_ready + индекс), book-web (поиск/скачивание/фронтенд), telegram-book-ingest (передача filename).
4. Переиндексация/репроцессинг книг для появления filename/description в индексе старых записей.
5. Откат: новые поля опциональны; старый код их игнорирует. Откат фронтенда — возврат к предыдущей сборке.

## Open Questions

(нет)