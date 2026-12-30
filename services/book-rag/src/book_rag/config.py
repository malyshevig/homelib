"""Конфигурация сервиса book-rag.

Все настройки читаются из переменных окружения. Сервис не разворачивает
инфраструктуру, а только подключается к внешним book-search, модели Qwen и
OpenSearch (для названий книг), поэтому их адреса обязательны. Секреты не
логируются.
"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Настройки сервиса, собранные из переменных окружения."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Сервис семантического поиска (ретрив чанков)
    book_search_url: str

    # Внешняя модель Qwen (OpenAI-совместимый API vLLM)
    llm_url: str = "http://chuk:8000/v1"
    llm_model: str = "Qwen/Qwen4-35B-A3B-FP8"
    # vLLM не требует реальной авторизации — заглушка по умолчанию
    llm_api_key: str = "EMPTY"

    # OpenSearch (каталог book-catalog) — резолв названий книг, best-effort
    opensearch_url: str
    opensearch_user: str
    opensearch_password: str
    opensearch_index: str = "homelib"

    # Langfuse (LLM-observability, трассировка RAG-потока); best-effort:
    # без ключей трассировка выключена. Ключи — секреты, в логи не выводятся.
    langfuse_host: str = "http://chuk:3000"
    langfuse_public_key: str | None = None
    langfuse_secret_key: str | None = None

    # Поведение сервиса
    top_k: int = 5
    port: int = 8088
    log_level: str = "INFO"
