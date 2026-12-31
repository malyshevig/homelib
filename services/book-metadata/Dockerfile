# Образ сервиса book-metadata (обогащение книг библиографическими данными).
# Миграции PostgreSQL включены в образ и применяются при старте контейнера
# (см. command в docker-compose: `alembic upgrade head && python -m book_metadata`).
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DEFAULT_TIMEOUT=120

WORKDIR /app

# Манифест и исходники копируются до установки, чтобы слой зависимостей кэшировался
COPY pyproject.toml ./
COPY src/ ./src/
# Миграции alembic — для применения при старте контейнера
COPY alembic.ini ./
COPY migrations/ ./migrations/

RUN pip install --upgrade pip && pip install .

CMD ["python", "-m", "book_metadata"]
