# book-metadata — Spec Delta

## MODIFIED Requirements

### Requirement: Публикация события book.meta_ready

После успешного сохранения метаданных в базу сервис ДОЛЖЕН (SHALL) публиковать событие `book.meta_ready` в exchange `homelib.ingest` (routing key `book.meta_ready`) с библиографическими данными книги, временем обогащения, а также именем исходного файла (`filename`) и описанием (`description` — caption сообщения Telegram); эти поля аддитивны и могут быть `null`. При пропуске книги событие НЕ ДОЛЖНО (MUST NOT) публиковаться.

#### Scenario: Событие опубликовано после успешного обогащения
- **WHEN** метаданные книги успешно сохранены в базу данных
- **THEN** в exchange публикуется событие `book.meta_ready` с SHA-256 книги, ISBN, ключом Markdown, названием, авторами, издательством, годом, источником, временем обогащения, `filename` и `description`

#### Scenario: Пропуск книги без публикации события
- **WHEN** книга пропущена (уже обработана и не дообогащается)
- **THEN** событие `book.meta_ready` не публикуется