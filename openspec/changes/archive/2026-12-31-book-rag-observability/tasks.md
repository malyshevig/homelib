# Tasks

## 1. book-rag: интеграция Langfuse

- [x] 1.1 Зависимость `langfuse` в `pyproject.toml`; конфиг `config.py`: `LANGFUSE_HOST` (дефолт `http://chuk:3000`), `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` (опциональные — без них трассировка выключена). Проверка: юнит-тест загружает настройки и дефолты.
- [x] 1.2 `RagAgent`: параметр `callbacks` (список LangChain-колбэков), передаётся в `chain.ainvoke(..., config={"callbacks": ...})`; `main.py`: создание Langfuse `CallbackHandler` при заданных ключах и передача в `RagAgent`; best-effort (без ключей — пустой список, ошибки трассировки не ломают `ask()`). Проверка: тесты с фейковым колбэком — колбэки передаются в цепочку; без ключей трассировка выключена; сбой колбэка не ломает ответ.

## 2. Развёртывание

- [x] 2.1 `docker-compose.yml` и `docker-compose.full.yml`: добавить book-rag переменные `LANGFUSE_HOST/PUBLIC_KEY/SECRET_KEY`; `.env.example`: заглушки `LANGFUSE_*`. Проверка: `docker compose config` валиден.

## 3. Интеграционная проверка

- [ ] 3.1 Сквозной прогон на реальном Langfuse (`chuk:3000`) + book-search/Qwen/OpenSearch: `POST /ask` с включённой трассировкой → ответ и ссылки работают (best-effort не ломает), трейс появляется в Langfuse. Проверка: сквозной прогон и сверка ответа (+ трейс в Langfuse).

## Workflow follow-up

- После проверки и подтверждения пользователя заархивировать изменение `book-rag-observability` (синхронизировать delta-спеку `book-rag` в основную спецификацию).
