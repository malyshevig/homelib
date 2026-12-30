# Design

## Context

См. proposal.md — Why. book-rag — RAG-агент (LangChain + Qwen). Langfuse развёрнут на `chuk:3000` (версия 4.101.0, health OK). Langfuse предоставляет Python SDK с `CallbackHandler` для LangChain: трассировка LLM-вызовов (промпт, генерация, токены, задержки).

## Goals / Non-Goals

**Goals:**
- Трассировать RAG-поток book-rag в Langfuse (вопрос, контекст, генерация, ответ).
- Не ломать сервис при недоступности Langfuse (best-effort).

**Non-Goals:**
- Трассировка других сервисов (только book-rag использует LLM).
- Развёртывание Langfuse — внешний ресурс.
- Оценки/датасеты/prompt-management Langfuse (только трассировка).

## Decisions

### 1. Интеграция: langfuse SDK + LangChain CallbackHandler

Зависимость `langfuse`. SDK создаёт `CallbackHandler` (из `langfuse.langchain`), который attaches к вызову цепочки LangChain. Трассировка отправляется в фоновом режиме (SDK буферизует и флашит асинхронно) — не блокирует ответ.

### 2. Точка подключения — RAG-цепочка

`RagAgent` получает список `callbacks` (конструктор). В `ask()` обработчики передаются в вызов цепочки: `chain.ainvoke(input, config={"callbacks": self._callbacks})`. Трасса захватывает промпт (контекст + вопрос) и генерацию Qwen. Ретрив (book-search) происходит до цепочки; его трассировка — возможное будущее улучшение (основная ценность — трасса генерации).

### 3. Best-effort

- Если ключи Langfuse не заданы — `callbacks` пуст, трассировка выключена (сервис работает как прежде).
- Ошибки отправки трасс не должны ломать `ask()`: SDK langfuse глотает сетевые ошибки при флаше (фоновый поток); дополнительно обработчик оборачивается так, сбой трассировки не пробрасывался в ответ.
- Langfuse не проверяется при старте (не входит в readiness) — это best-effort observability, а не зависимость рантайма.

### 4. Конфигурация

`LANGFUSE_HOST` (дефолт `http://chuk:3000`), `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` (опциональные — без них трассировка выключена). Ключи — секреты: в `.env` (gitignore), в `.env.example` — заглушки; в логи не выводятся.

### 5. Compose

В оба compose-файла book-rag добавляются `LANGFUSE_HOST/PUBLIC_KEY/SECRET_KEY` (из `.env`). Langfuse — внешний (не сервис compose).

## Risks / Trade-offs

- [Langfuse недоступен] → best-effort: трассы не отправляются, ответы выдаются; readiness не зависит от Langfuse.
- [Фоновый флаш SDK] → трассы могут отправляться с задержкой; при завершении процесса — flush (SDK делает это при shutdown).
- [Лишние сетевые вызовы] → трассировка только в book-rag (один LLM-сервис), объём мал.

## Migration Plan

1. Задать `LANGFUSE_HOST/PUBLIC_KEY/SECRET_KEY` в `.env`.
2. Пересобрать/перезапустить book-rag.
3. Проверка: `POST /ask` → трейс появился в Langfuse (chuk:3000).
4. Откат: убрать ключи (трассировка выключается) или откатить образ.

## Open Questions

- Трассировать ли ретрив (book-search) отдельным спаном — отложено.
