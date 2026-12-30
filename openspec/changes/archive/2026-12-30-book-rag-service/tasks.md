# Tasks

## 1. book-rag: каркас и конфигурация

- [x] 1.1 Создать подпроект `services/book-rag/`: `pyproject.toml` (langchain-core, langchain-openai, httpx, opensearch-py, fastapi, uvicorn, pydantic-settings; dev: pytest, pytest-asyncio), `src/book_rag/`, `tests/`, `Dockerfile`. Проверка: `pip install -e .` и запуск `pytest` проходят без ошибок.
- [x] 1.2 Конфигурация `config.py` на pydantic-settings: `BOOK_SEARCH_URL`, `LLM_URL` (дефолт `http://chuk:8000/v1`), `LLM_MODEL` (дефолт `Qwen/Qwen4-35B-A3B-FP8`), `LLM_API_KEY` (опционально, дефолт `EMPTY`), `OPENSEARCH_URL/USER/PASSWORD/INDEX`, `TOP_K` (дефолт 5), `PORT` (дефолт 8088), `LOG_LEVEL`. Проверка: юнит-тест загружает настройки и падает при отсутствии обязательных полей.

## 2. book-rag: компоненты RAG

- [x] 2.1 Ретривер через book-search (`retriever.py`): кастомный LangChain `Retriever`, вызывающий `POST {BOOK_SEARCH_URL}/search`, чанки → `Document(text, metadata={sha256, markdown_s3_key})`. Проверка: тесты с mock-httpx — документы, пустой результат, ошибка сети.
- [x] 2.2 Резолв названий через OpenSearch (`titles.py`): `sha256 -> title` по индексу book-catalog; best-effort (при отсутствии/недоступности — title=None). Проверка: тесты с фейковым OpenSearch-клиентом.
- [x] 2.3 RAG-цепочка (`rag.py`): prompt (контекст + вопрос + «не выдумывать») → `ChatOpenAI` (Qwen) → ответ; при пустом контексте — «недостаточно данных» без вызова модели. Проверка: тесты с фейковым LLM — ответ по контексту, пустой контекст.

## 3. book-rag: API и здоровье

- [x] 3.1 Эндпоинт `POST /ask {question, top_k?}` → `{answer, references:[{sha256, title}]}`; пустой вопрос → 422; сбой book-search/модели → 5xx. Проверка: тесты с TestClient.
- [x] 3.2 Health-эндпоинты `/healthz` (liveness) и `/readyz` (readiness: book-search, модель). Проверка: тесты — ready при доступных ресурсах и «не готов» при недоступном.

## 4. book-rag: запуск

- [x] 4.1 `main.py`: стартовая проверка ресурсов (book-search, модель), uvicorn, корректная обработка SIGTERM. Проверка: тесты запуска.

## 5. Интеграционная проверка

- [x] 5.1 Сквозной прогон на реальных book-search/Qwen/OpenSearch: `POST /ask` → ответ со ссылками на книги (sha256 + название). Проверка: сквозной прогон и сверка ответа.

## Workflow follow-up

- После проверки и подтверждения пользователя заархивировать изменение `book-rag-service` (синхронизировать delta-спеку `book-rag` в основную спецификацию).
