# Tasks

## 1. Событие book.meta_ready и паблишер

- [x] 1.1 Добавить в `events.py` dataclass `BookMetaReadyEvent` (контракт: `event_version`, `sha256`, `isbn`, `markdown_s3_key`, `title`, `authors`, `source`, `enriched_at`) и метод `to_json`. Проверка: юнит-тест сериализации в `test_events.py` — все поля присутствуют, дата в ISO-формате.
- [x] 1.2 Добавить в `rabbitmq.py` паблишер (по образцу `BookEventPublisher` из book-converter): идемпотентное объявление exchange и публикация `Message` с routing key `book.meta_ready`. Проверка: юнит-тест с фейковым каналом в `test_rabbitmq.py` — верный routing key и тело события.

## 2. Конвейер и публикация в обработчике

- [x] 2.1 Изменить `process_event` так, чтобы она возвращала сохранённую `BookMetadata` (или `None` при пропуске) вместо строки статуса. Проверка: тесты конвейера в `test_pipeline.py` — при успехе возвращается метаданные, при пропуске — `None`.
- [x] 2.2 Изменить обработчик в `main.py`: после commit транзакции метаданных, если `process_event` вернула `BookMetadata`, собрать и опубликовать `book.meta_ready`; вынести логику «обработка + commit + публикация» в отдельную функцию для тестируемости. Проверка: юнит-тест обработчика — событие публикуется при успехе и не публикуется при пропуске.

## 3. Интеграционная проверка

- [x] 3.1 Сквозной прогон на тестовых RabbitMQ/S3/PostgreSQL: `book.converted` → запись в `book_metadata` + перехваченное событие `book.meta_ready` с контрактом из спеки. Проверка: интеграционный тест в `test_integration.py` — событие перехвачено, запись сверена в БД.

## Workflow follow-up

- После проверки и подтверждения пользователя заархивировать изменение `book-metadata-publish-event` (синхронизировать delta-спеку `book-metadata` в основную спецификацию).
