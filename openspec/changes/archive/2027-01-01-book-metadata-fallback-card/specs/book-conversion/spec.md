# book-conversion — Spec Delta

## MODIFIED Requirements

### Requirement: Публикация события конвертации

После успешного сохранения Markdown сервис ДОЛЖЕН (SHALL) публиковать событие `book.converted` в exchange `homelib.ingest` с routing key `book.converted`, содержащее SHA-256 книги, ключ сохранённого Markdown-объекта, а также поля `caption` и `filename`, проброшенные из входного события `book.ingested` (могут быть `null`, если соответствующих полей во входном событии нет). Поля аддитивны: потребители, не знающие их, продолжают обрабатывать событие.

#### Scenario: Конвертация завершена
- **WHEN** Markdown сохранён в S3
- **THEN** в брокер публикуется событие `book.converted` с SHA-256, ключом Markdown, `caption` и `filename`

#### Scenario: Во входном событии нет caption
- **WHEN** входное событие `book.ingested` не содержит поля `caption`
- **THEN** событие `book.converted` публикуется с `caption = null` и непустым `filename`