# book-web — Spec Delta

## MODIFIED Requirements

### Requirement: Повторная обработка книги через RabbitMQ

Сервис ДОЛЖЕН (SHALL) предоставлять повторную обработку книги без метаданных публикацией события в RabbitMQ (exchange `homelib.ingest`). Тип события определяется состоянием книги в S3: markdown присутствует — публикуется `book.converted`; отсутствует — `book.ingested`. События ДОЛЖНЫ содержать поле `caption` со значением `description` карточки из book-cards (может быть `null`) — для создания потребителем карточки без библиографии с названием из данных Telegram.

#### Scenario: Повторная обработка сконвертированной книги
- **GIVEN** книга имеет markdown в S3, но не имеет записи в `book_metadata`
- **WHEN** пользователь запускает повторную обработку книги
- **THEN** сервис публикует событие `book.converted` (поля `sha256`, `s3_key`, `markdown_s3_key`, `format`, `caption`) в exchange `homelib.ingest`

#### Scenario: Повторная обработка несконвертированной книги
- **GIVEN** книга не имеет markdown в S3
- **WHEN** пользователь запускает повторную обработку книги
- **THEN** сервис публикует событие `book.ingested` (поля `sha256`, `s3_key`, `mime_type`, `filename`, `caption`) в exchange `homelib.ingest`

#### Scenario: Книга не найдена
- **WHEN** повторная обработка запрошена для `sha256`, отсутствующего в `book-cards`
- **THEN** сервис возвращает 404

#### Scenario: RabbitMQ недоступен
- **WHEN** RabbitMQ недоступен при публикации события
- **THEN** сервис возвращает ошибку 5xx, процесс не падает