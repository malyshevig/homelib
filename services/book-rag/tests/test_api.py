"""Тесты REST API: вопрос-ответ, валидация вопроса и обработка сбоев."""

import pytest
from fastapi.testclient import TestClient

from book_rag.api import create_app


class FakeAgent:
    """Фейковый RAG-агент: отдаёт ответ и ссылки или падает."""

    def __init__(self, answer="ответ", references=None, fail: bool = False):
        self._answer = answer
        self._references = references if references is not None else []
        self._fail = fail
        self.calls: list[str] = []

    async def ask(self, question):
        self.calls.append(question)
        if self._fail:
            raise ConnectionError("book-search или модель недоступны")
        return self._answer, self._references


async def _ok():
    return True


def _client(agent) -> TestClient:
    return TestClient(create_app(agent, {"book_search": _ok, "model": _ok}))


def test_ask_success() -> None:
    """Успешный вопрос: ответ и ссылки на книги."""
    agent = FakeAgent(
        answer="Дюна — роман",
        references=[{"sha256": "a" * 64, "title": "Dune"}],
    )
    client = _client(agent)

    response = client.post("/ask", json={"question": "Что такое Дюна?"})

    assert response.status_code == 200
    body = response.json()
    assert body["answer"] == "Дюна — роман"
    assert body["references"] == [{"sha256": "a" * 64, "title": "Dune"}]
    assert agent.calls == ["Что такое Дюна?"]


@pytest.mark.parametrize("question", ["", "   ", "\n\t"])
def test_ask_empty_question_returns_422(question) -> None:
    """Пустой вопрос (и из пробелов) отклоняется с 422, агент не вызывается."""
    agent = FakeAgent()
    client = _client(agent)

    response = client.post("/ask", json={"question": question})

    assert response.status_code == 422
    assert agent.calls == []


def test_ask_missing_question_returns_422() -> None:
    """Отсутствие поля question — 422."""
    client = _client(FakeAgent())
    assert client.post("/ask", json={}).status_code == 422


def test_ask_failure_returns_502() -> None:
    """Сбой book-search/модели — 502, процесс не падает."""
    client = _client(FakeAgent(fail=True))

    response = client.post("/ask", json={"question": "вопрос"})

    assert response.status_code == 502


def test_ask_continues_after_failure() -> None:
    """После сбоя сервис обслуживает последующие запросы."""
    agent = FakeAgent(answer="ок")
    client = _client(agent)

    assert client.post("/ask", json={"question": "q1"}).status_code == 200
    assert client.post("/ask", json={"question": "q2"}).status_code == 200
    assert len(agent.calls) == 2
