"""Конфигурация сервиса book-indexer.

Все настройки читаются из переменных окружения. Сервис не разворачивает
инфраструктуру, а только подключается к внешним RabbitMQ, S3, Qdrant и сервису
модели эмбеддингов, поэтому их учётные данные обязательны. Секреты не логируются.
"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Настройки сервиса, собранные из переменных окружения."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Внешний брокер сообщений
    rabbitmq_url: str
    rabbitmq_exchange: str = "homelib.ingest"

    # Внешнее объектное хранилище
    s3_endpoint_url: str
    s3_bucket: str
    s3_access_key: str
    s3_secret_key: str

    # Внешний сервис модели эмбеддингов (bge-m3, OpenAI-совместимый API)
    embeddings_url: str
    embeddings_model: str = "BAAI/bge-m3"

    # Внешняя векторная база
    qdrant_url: str
    qdrant_collection: str = "homelib"
    qdrant_api_key: str | None = None

    # Параметры разбиения на чанки и эмбеддингов
    # Символьный чанкинг с запасом удерживает чанки в лимите токенов bge-m3
    chunk_size: int = 2000
    chunk_overlap: int = 300
    embed_batch_size: int = 32

    # Поведение сервиса
    log_level: str = "INFO"
    health_port: int = 8084
    max_attempts: int = 5

    # Распределённая трассировка (OpenTelemetry → Jaeger)
    tracing_endpoint: str = "http://localhost:4318/v1/traces"
    tracing_enabled: bool = True
