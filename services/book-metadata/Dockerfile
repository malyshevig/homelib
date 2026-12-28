# Образ сервиса book-metadata (обогащение книг библиографическими данными).
# Миграции PostgreSQL применяются отдельной командой (alembic upgrade head).
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Манифест и исходники копируются до установки, чтобы слой зависимостей кэшировался
COPY pyproject.toml ./
COPY src/ ./src/

RUN pip install --upgrade pip && pip install .

CMD ["python", "-m", "book_metadata"]
