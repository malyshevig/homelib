# Образ сервиса book-web (WEB UI каталога книг).
# Multi-stage: сборка React-фронтенда (node) → рантайм python с API и статикой.
FROM node:18-slim AS frontend-build
WORKDIR /frontend
# Манифест отдельно — чтобы слой зависимостей кэшировался
COPY frontend/package.json ./
RUN npm install
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DEFAULT_TIMEOUT=120

WORKDIR /app

# Манифест и исходники бэкенда копируются до установки, чтобы слой зависимостей кэшировался
COPY pyproject.toml ./
COPY src/ ./src/

RUN pip install --upgrade pip && pip install .

# Статика собранного фронтенда (отдаётся FastAPI из /app/static)
COPY --from=frontend-build /frontend/dist ./static

CMD ["python", "-m", "book_web"]
