"""REST API сервиса book-rag: эндпоинт вопрос-ответ и health.

``POST /ask`` принимает вопрос на естественном языке и возвращает сгенерированный
ответ со ссылками на книги-источники. Пустой вопрос → 422 (валидация pydantic).
Сбой book-search или модели → 502: процесс не падает, последующие запросы
обслуживаются. Количество чанков для ретрива задаётся настройкой сервиса (TOP_K).
"""

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field, model_validator

from book_rag.health import HealthCheck, add_health_routes


class AskRequest(BaseModel):
    """Запрос вопрос-ответ: текст вопроса на естественном языке."""

    question: str = Field(min_length=1)

    @model_validator(mode="after")
    def _question_not_blank(self) -> "AskRequest":
        """Вопрос из одних пробелов считается пустым."""
        if not self.question.strip():
            raise ValueError("question не может быть пустым")
        return self


class Reference(BaseModel):
    """Ссылка на книгу-источник: SHA-256 и название (название может отсутствовать)."""

    sha256: str
    title: str | None = None


class AskResponse(BaseModel):
    """Ответ на вопрос со ссылками на книги-источники."""

    answer: str
    references: list[Reference]


def create_app(agent, checks) -> FastAPI:
    """Создаёт FastAPI-приложение с эндпоинтом вопрос-ответ и health.

    ``agent`` — RAG-агент (``RagAgent``), ``checks`` — именованные проверки
    готовности (book-search, модель).
    """
    app = FastAPI(title="book-rag")
    add_health_routes(app, checks)

    @app.post("/ask", response_model=AskResponse)
    async def ask(request: AskRequest) -> AskResponse:
        try:
            answer, references = await agent.ask(request.question)
        except Exception as exc:  # noqa: BLE001 — сбой book-search/модели = 502
            raise HTTPException(
                status_code=502, detail=f"Ошибка генерации ответа: {exc}"
            ) from exc
        return AskResponse(answer=answer, references=references)

    return app
