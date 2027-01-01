"""Конфигурация сервиса book-metadata.

Все настройки читаются из переменных окружения. Сервис не разворачивает
инфраструктуру, а только подключается к внешним RabbitMQ, S3 и PostgreSQL,
поэтому их учётные данные обязательны. Секреты не логируются.
"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Настройки сервиса, собранные из переменных окружения."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Внешний брокер сообщений
    rabbitmq_url: str
    rabbitmq_exchange: str = "homelib.ingest"

    # Внешнее объектное хранилище (чтение Markdown-файлов книг)
    s3_endpoint_url: str
    s3_bucket: str
    s3_access_key: str
    s3_secret_key: str

    # Внешняя база данных сервиса (PostgreSQL)
    database_url: str

    # Сервис карточек книг (fallback-название для карточки без библиографии:
    # description карточки = caption сообщения Telegram)
    book_cards_url: str

    # Локальный REST-сервис метаданных по ISBN (ISBN Book Lookup Service):
    # сам пробует isbnlib, затем LLM-агент с веб-поиском. Из контейнера хост
    # доступен как host.docker.internal (см. docker-compose).
    metadata_service_url: str
    # Таймаут обращения к REST-сервису, секунд. Щедрый: LLM-fallback (веб-поиск
    # + генерация) может занимать десятки секунд.
    metadata_service_timeout: float = 120.0

    # Поведение сервиса
    log_level: str = "INFO"
    health_port: int = 8083
    max_attempts: int = 5

    # Распределённая трассировка (OpenTelemetry → Jaeger)
    tracing_endpoint: str = "http://localhost:4318/v1/traces"
    tracing_enabled: bool = True
