# Proposal

## Why

Появился локальный REST-сервис «ISBN Book Lookup Service» (`localhost:8025`),
который по ISBN возвращает библиографические метаданные: сначала пробует
isbnlib, а при отсутствии результата подключает LLM-агент с веб-поиском
(DuckDuckGo). Это решает главную проблему текущего конвейера — книги, которых
нет ни в одном источнике isbnlib (Open Library / wiki / Google Books), раньше
пропадали в карточку без библиографии; теперь для них метаданные находит LLM-
fallback (пример: Kayl «Познакомьтесь, JavaScript», ISBN 9785446118755 — не
находился ни в одном сервисе isbnlib, а REST-сервис возвращает полные данные).

## What Changes

- book-metadata получает метаданные по ISBN через локальный REST-сервис
  (`GET /api/v1/books/{isbn}`) вместо цепочки isbnlib-сервисов
  (openl → wiki → goob). Цепочка fallback больше не нужна: REST-сервис сам
  пробует isbnlib, затем LLM-агент.
- Настройка `METADATA_SERVICES` (цепочка сервисов) заменяется на
  `METADATA_SERVICE_URL` (адрес REST-сервиса). Из контейнера хост доступен как
  `host.docker.internal:8025` (`extra_hosts` уже настроен).
- Извлечение ISBN из Markdown (`isbn.extract_isbn`) остаётся на isbnlib
  (regex/валидация контрольной суммы) — REST-сервис принимает уже готовый ISBN.
- Обработка ответов REST-сервиса: `200` — метаданные; `400`/`404` (ISBN не
  найден/некорректен) — пропуск (как раньше «ISBN не найден»); сетевая ошибка
  или `5xx` — повтор в пределах лимита с backoff.
- Поле `source` записи метаданных теперь принимает значения `isbnlib` и `llm`
  (из ответа REST-сервиса) вместо имён isbnlib-сервисов (`openl`/`wiki`/`goob`).
- **Совместимость**: контракт события `book.meta_ready` не меняется; меняется
  только источник данных и набор значений `source`.

## Capabilities

### New Capabilities

(нет)

### Modified Capabilities

- `book-metadata`: требование «Получение метаданных по ISBN» — источник
  метаданных меняется с цепочки isbnlib-сервисов на локальный REST-сервис;
  меняются обработка ответов, настройка адреса сервиса и значения `source`.

## Impact

- `services/book-metadata`: новый клиент REST-сервиса (вместо
  `isbn.fetch_metadata`), `config.py` (`METADATA_SERVICE_URL` вместо
  `METADATA_SERVICES`), `pipeline.py` (вызов клиента, маппинг полей ответа),
  `main.py` (провязка настройки), тесты.
- `docker-compose.yml`: переменная `METADATA_SERVICE_URL` для book-metadata.
- Зависимость `isbnlib` сохраняется (нужна для `extract_isbn`).
- Внешний REST-сервис `localhost:8025` становится новой внешней зависимостью
  book-metadata (аналогично book-cards): сервис к нему подключается, но не
  разворачивает его.