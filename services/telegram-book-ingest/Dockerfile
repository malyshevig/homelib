# Образ сервиса telegram-book-ingest.
# Точка запуска будет добавлена в задаче 5.1 вместе с main.py.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Манифест и исходники копируются до установки, чтобы слой зависимостей кэшировался
COPY pyproject.toml ./
COPY src/ ./src/

RUN pip install --upgrade pip && pip install .

CMD ["python", "-c", "import telegram_book_ingest"]