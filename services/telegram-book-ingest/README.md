# telegram-book-ingest

Микросервис для библиотеки homelib: собирает книжные файлы из диалогов
Telegram, складывает их в S3-совместимое хранилище и публикует события
о новых книгах в RabbitMQ.

Источник диалогов — папка чатов Telegram (название задаётся в настройках).
Для нового диалога обработка идёт с первого сообщения, для уже известного —
с сохранённого курсора (timestamp последнего обработанного сообщения).

## Требования

- Python 3.12+
- Внешние ресурсы: PostgreSQL, MinIO/S3, RabbitMQ (сервис их не разворачивает,
  а только подключается).

## Установка

```bash
cd services/telegram-book-ingest
python -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

## Переменные окружения

Создайте `.env` (файл в `.gitignore`) по образцу ниже.

| Переменная | Обяз. | Описание |
|---|---|---|
| `TELEGRAM_API_ID` | да | API ID с my.telegram.org |
| `TELEGRAM_API_HASH` | да | API hash с my.telegram.org |
| `TELEGRAM_SESSION` | да | StringSession после авторизации |
| `TELEGRAM_FOLDER` | да | Название папки чатов Telegram |
| `DATABASE_URL` | да | DSN PostgreSQL, `postgresql+asyncpg://...` |
| `S3_ENDPOINT_URL` | да | Эндпоинт MinIO/S3 |
| `S3_BUCKET` | да | Имя бакета |
| `S3_ACCESS_KEY` | да | Ключ S3 |
| `S3_SECRET_KEY` | да | Секрет S3 |
| `RABBITMQ_URL` | да | AMQP URL |
| `MAX_FILE_SIZE_MB` | да | Лимит размера файла |
| `FOLDER_REFRESH_SECONDS` | нет | Интервал перечитывания папки (по умолчанию 300) |
| `RABBITMQ_EXCHANGE` | нет | Exchange (по умолчанию `homelib.ingest`) |
| `LOG_LEVEL` | нет | Уровень логов (по умолчанию `INFO`) |
| `HEALTH_PORT` | нет | Порт health-эндпоинтов (по умолчанию 8080) |

## Одноразовая авторизация Telethon

```bash
.venv/bin/python scripts/telegram_auth.py
```

Скрипт запросит номер телефона и код подтверждения, после входа напечатает
готовую строку. Вставьте её в `.env` как `TELEGRAM_SESSION`. Сессию не коммитьте.

## Настройка папки чатов

Создайте в Telegram папку (например, `books`) и добавьте в неё каналы, группы
и личные чаты с книгами. Укажите название папки в `TELEGRAM_FOLDER`. Сервис
находит папку по названию и обрабатывает все её диалоги.

## Миграции

```bash
.venv/bin/alembic upgrade head
```

URL базы берётся из `DATABASE_URL`. Сервис при старте проверяет, что миграции
применены, и иначе завершается с подсказкой.

## Запуск

```bash
.venv/bin/python -m telegram_book_ingest
```

Сервис подключается к ресурсам, находит папку, выполняет первичную загрузку
и live-обход диалогов, а также фоновый ретрай неопубликованных событий.
Остановка — `SIGTERM`/`SIGINT`: курсоры уже сохранены в БД, перезапуск
продолжает с них без потерь.

## Тесты

```bash
.venv/bin/python -m pytest
```

Юнит-тесты не требуют внешних сервисов. Интеграционные (БД) — при заданном
`DATABASE_URL`; без него они пропускаются.

## Health-эндпоинты

Поднимаются в том же процессе на порту `HEALTH_PORT` (по умолчанию 8080):

- `GET /healthz` — liveness, без внешних проверок.
- `GET /readyz` — readiness: проверяет PostgreSQL, S3 и RabbitMQ; при
  недоступности любого ресурса возвращает 503 со списком недоступных.