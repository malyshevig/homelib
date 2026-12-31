# Образ сервиса book-converter (конвертация PDF/EPUB в Markdown).
# Тяжёлые конвертеры (marker, pandoc) ставятся через extra `conversion`.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DEFAULT_TIMEOUT=120

WORKDIR /app

# Манифест и исходники копируются до установки, чтобы слой зависимостей кэшировался
COPY pyproject.toml ./
COPY src/ ./src/

RUN pip install --upgrade pip && pip install ".[conversion]"

CMD ["python", "-m", "book_converter"]