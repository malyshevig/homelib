# Design

## Context

См. proposal.md — Why. В homelib есть семантический поиск по чанкам книг (book-search: `POST /search {query, top_k}` → `[{vector, text, sha256, markdown_s3_key}]`, поверх Qdrant) и каталог в OpenSearch (book-catalog: `homelib`, поля sha256/title/authors/...). Модель Qwen (`http://chuk:8000/v1`, OpenAI-совместимый API, без авторизации) — для генерации ответа. book-rag связывает их в RAG-агент на LangChain.

## Goals / Non-Goals

**Goals:**
- Отвечать на вопросы по содержимому книг со ссылками на источники.
- Не выдумывать ответ при отсутствии релевантного контекста.
- Переиспользовать существующий book-search для ретрива.

**Non-Goals:**
- Развёртывание модели/Qdrant/OpenSearch — внешние ресурсы.
- Диалоговая память/история (один вопрос-ответ на запрос).
- Стриминг (REST вопрос-ответ).
- Изменение book-search / book-catalog.

## Decisions

### 1. Размещение и стек

Подпроект `services/book-rag/`: FastAPI (REST) + LangChain. Зависимости: `langchain-core` (Retriever, prompt, LCEL), `langchain-openai` (ChatOpenAI для Qwen), `httpx` (вызовы book-search), `opensearch-py` (названия книг), `fastapi`, `uvicorn`, `pydantic-settings`. Один процесс: REST-сервер (вопрос-ответ + health).

### 2. RAG-конвейер (LangChain)

```
question -> retriever(book-search) -> documents
         -> prompt(контекст + вопрос) -> ChatOpenAI(Qwen) -> answer
         -> references(sha256 + title из documents)
```

- **Ретривер**: кастомный `Retriever` (langchain-core), вызывающий `POST {BOOK_SEARCH_URL}/search {query, top_k}`; каждый чанк → `Document(page_content=text, metadata={sha256, markdown_s3_key})`.
- **Генерация**: `ChatPromptTemplate` (контекст + вопрос + инструкция отвечать по контексту и не выдумывать) → `ChatOpenAI` (Qwen) → `StrOutputParser`.
- **Без контекста**: если ретривер не вернул чанков — ответ «недостаточно данных» без вызова модели (не выдумывать).

### 3. Модель Qwen через LangChain

`ChatOpenAI(base_url=LLM_URL, api_key=LLM_API_KEY or "EMPTY", model=LLM_MODEL, temperature=...)`. vLLM не требует реальной авторизации — api_key по умолчанию заглушка.

### 4. Ссылки на книги (названия через OpenSearch)

book-search отдаёт `sha256`/`text`, но не название. Для ссылок `sha256 -> title` резолвим через OpenSearch (индекс book-catalog `homelib`, поле title) — `mget`/search по sha256. Если книги нет в индексе или OpenSearch недоступен — title=None (ссылка по sha256), без ошибки.

### 5. API

`POST /ask {question: str, top_k?: int=5}` → 200 `{answer: str, references: [{sha256, title}]}`. Пустой вопрос → 422. Сбой book-search/модели → 502/503 (процесс не падает).

### 6. Конфигурация

`pydantic-settings`, из окружения: `BOOK_SEARCH_URL`, `LLM_URL` (дефолт `http://chuk:8000/v1`), `LLM_MODEL` (дефолт `Qwen/Qwen4-35B-A3B-FP8`), `LLM_API_KEY` (опционально, дефолт `EMPTY`), `OPENSEARCH_URL/USER/PASSWORD/INDEX` (названия), `TOP_K` (дефолт 5), `PORT` (дефолт 8088), `LOG_LEVEL`. Секреты не логируются.

### 7. Здоровье

liveness — без внешних проверок; readiness — book-search (`GET /healthz`) и модель (`GET {LLM_URL}/models`). OpenSearch для readiness не обязателен (названия — best-effort).

## Risks / Trade-offs

- [LangChain — тяжёлая и быстро меняющаяся зависимость] → используем только ядро (langchain-core + langchain-openai), без лишних пакетов; фиксируем версии.
- [Названия через OpenSearch — доп. зависимость] → best-effort: при недоступности ссылка по sha256, ответ не ломается.
- [Галлюцинации модели] → промпт требует отвечать только по контексту; при пустом контексте — «недостаточно данных» без вызова модели.
- [book-search недоступен] → 502 на запрос, readiness «не готов».

## Migration Plan

1. Настроить доступы к book-search, Qwen (chuk:8000), OpenSearch и переменные окружения.
2. Собрать и развернуть book-rag.
3. Проверка: `POST /ask` с вопросом → ответ со ссылками на книги.
4. Откат: остановить контейнер; состояние отсутствует.

## Open Questions

- Нужен ли стриминг ответа в будущем (для длинных ответов).
- Оптимален ли `top_k` по умолчанию и размер контекста (лимит токенов Qwen).
