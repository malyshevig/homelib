"""Конфигурация сервиса telegram-book-ingest.

Все настройки читаются из переменных окружения. Сервис не разворачивает
инфраструктуру, а только подключается к внешним ресурсам, поэтому учётные
данные PostgreSQL, S3 и RabbitMQ обязательны.
"""

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Настройки сервиса, собранные из переменных окружения."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Telegram: MTProto user-сессия и папка чатов-источник
    telegram_api_id: int
    telegram_api_hash: str
    telegram_session: str
    telegram_folder: str
    folder_refresh_seconds: int = 300

    # Внешние ресурсы
    database_url: str
    s3_endpoint_url: str
    s3_bucket: str
    s3_access_key: str
    s3_secret_key: str
    rabbitmq_url: str
    rabbitmq_exchange: str = "homelib.ingest"

    # Сервис карточек книг (CRUD REST API)
    book_cards_url: str

    # Поведение сервиса
    log_level: str = "INFO"
    max_file_size_mb: int

    # Распределённая трассировка (OpenTelemetry → Jaeger)
    tracing_endpoint: str = "http://localhost:4318/v1/traces"
    tracing_enabled: bool = True

    @field_validator("telegram_folder")
    @classmethod
    def _folder_required(cls, value: str) -> str:
        """Пустое название папки недопустимо: источник диалогов не задан."""
        if not value.strip():
            raise ValueError(
                "TELEGRAM_FOLDER не задан: укажи название папки чатов Telegram"
            )
        return value.strip()

    @field_validator("telegram_session")
    @classmethod
    def _session_required(cls, value: str) -> str:
        """Без сессии сервис не может читать диалоги."""
        if not value.strip():
            raise ValueError(
                "TELEGRAM_SESSION не задан: выполни одноразовую авторизацию Telethon"
            )
        return value.strip()