"""Конфигурация сервиса book-web.

Все настройки читаются из переменных окружения. Сервис не разворачивает
инфраструктуру, а только подключается к внешним OpenSearch, PostgreSQL
(book-metadata), book-cards и S3, поэтому их адреса и учётные данные
обязательны. Секреты не логируются.
"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Настройки сервиса, собранные из переменных окружения."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Внешний поисковый движок OpenSearch (индекс book-catalog)
    opensearch_url: str
    opensearch_user: str
    opensearch_password: str
    opensearch_index: str = "homelib"
    opensearch_verify_certs: bool = False

    # PostgreSQL book-metadata (чтение библиографии: авторы, издательства, карточки)
    book_metadata_database_url: str

    # Сервис карточек книг (s3_key и mime_type оригинала)
    book_cards_url: str

    # Сервис семантического поиска (book-search: Qdrant + эмбеддинги).
    # Адрес внутри docker-сети; переопределяется переменной BOOK_SEARCH_URL.
    book_search_url: str = "http://book-search:8085"

    # Внешний RabbitMQ (публикация событий повторной обработки книг)
    rabbitmq_url: str

    # Внешнее объектное хранилище (оригиналы книг для рендера первой страницы)
    s3_endpoint_url: str
    s3_bucket: str
    s3_access_key: str
    s3_secret_key: str

    # Поведение сервиса
    port: int = 8087
    log_level: str = "INFO"
