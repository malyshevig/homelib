"""Конфигурация сервиса book-converter.

Все настройки читаются из переменных окружения. Сервис не разворачивает
инфраструктуру, а только подключается к внешним RabbitMQ и S3, поэтому их
учётные данные обязательны.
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

    # Поведение сервиса
    log_level: str = "INFO"
    health_port: int = 8082
    max_attempts: int = 5

    # Распределённая трассировка (OpenTelemetry → Jaeger)
    tracing_endpoint: str = "http://localhost:4318/v1/traces"
    tracing_enabled: bool = True