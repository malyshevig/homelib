"""Конфигурация сервиса book-search.

Все настройки читаются из переменных окружения. Сервис не разворачивает
инфраструктуру, а только подключается к внешним сервису модели эмбеддингов
(bge-m3) и Qdrant, поэтому их адреса обязательны. Секреты не логируются.
"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Настройки сервиса, собранные из переменных окружения."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Внешний сервис модели эмбеддингов (bge-m3, OpenAI-совместимый API)
    embeddings_url: str
    embeddings_model: str = "BAAI/bge-m3"

    # Внешняя векторная база (коллекцию создаёт book-indexer)
    qdrant_url: str
    qdrant_collection: str = "homelib"
    qdrant_api_key: str | None = None

    # Поведение сервиса
    port: int = 8085
    log_level: str = "INFO"
    max_attempts: int = 5
