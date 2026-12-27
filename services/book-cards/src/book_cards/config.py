"""Конфигурация сервиса book-cards.

Все настройки читаются из переменных окружения. Сервис не разворачивает
инфраструктуру, а только подключается к внешней базе данных, поэтому
учётные данные PostgreSQL обязательны.
"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Настройки сервиса, собранные из переменных окружения."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Внешняя база данных карточек книг
    database_url: str

    # Поведение сервиса
    log_level: str = "INFO"
    port: int = 8081