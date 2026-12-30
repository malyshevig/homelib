"""Конфигурация сервиса book-catalog.

Все настройки читаются из переменных окружения. Сервис не разворачивает
инфраструктуру, а только подключается к внешним OpenSearch и RabbitMQ, поэтому
их адреса и учётные данные обязательны. Секреты не логируются.
"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Настройки сервиса, собранные из переменных окружения."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Внешний поисковый движок OpenSearch (HTTPS с авторизацией)
    opensearch_url: str
    opensearch_user: str
    opensearch_password: str
    opensearch_index: str = "homelib"
    # Self-signed сертификат в dev; для продакшена — true + CA-сертификат
    opensearch_verify_certs: bool = False

    # Внешний брокер сообщений
    rabbitmq_url: str
    rabbitmq_exchange: str = "homelib.ingest"

    # Поведение сервиса
    port: int = 8086
    log_level: str = "INFO"
    max_attempts: int = 5

    # Распределённая трассировка (OpenTelemetry → Jaeger)
    tracing_endpoint: str = "http://localhost:4318/v1/traces"
    tracing_enabled: bool = True
