"""Тесты RAG-цепочки: ответ по контексту, отсутствие контекста — без выдумок, ссылки."""

import pytest
from langchain_core.documents import Document

from book_rag.rag import NO_CONTEXT_ANSWER, RagAgent, format_context


class FakeRetriever:
    def __init__(self, docs):
        self._docs = docs
        self.calls: list[str] = []

    async def ainvoke(self, question):
        self.calls.append(question)
        return self._docs


class FakeChain:
    def __init__(self, answer="Ответ по контексту"):
        self._answer = answer
        self.calls: list[dict] = []

    async def ainvoke(self, payload):
        self.calls.append(payload)
        return self._answer


class FakeTitleResolver:
    def __init__(self, titles=None):
        self._titles = titles or {}

    async def resolve(self, sha256s):
        return {s: self._titles[s] for s in sha256s if s in self._titles}


def _doc(sha256: str, text: str = "чанк") -> Document:
    return Document(page_content=text, metadata={"sha256": sha256, "markdown_s3_key": None})


@pytest.mark.asyncio
async def test_ask_returns_answer_and_references() -> None:
    """Есть контекст — ответ от цепочки + ссылки (sha256 + title)."""
    sha = "a" * 64
    retriever = FakeRetriever([_doc(sha, "Отрывок о Дюне")])
    chain = FakeChain("Это Дюна")
    resolver = FakeTitleResolver({sha: "Dune"})
    agent = RagAgent(retriever, chain, resolver)

    answer, references = await agent.ask("Что такое Дюна?")

    assert answer == "Это Дюна"
    assert references == [{"sha256": sha, "title": "Dune"}]
    # Контекст и вопрос переданы в цепочку
    assert chain.calls[0]["context"] == "Отрывок о Дюне"
    assert chain.calls[0]["question"] == "Что такое Дюна?"


@pytest.mark.asyncio
async def test_ask_no_context_returns_no_hallucination() -> None:
    """Нет чанков — ответ «недостаточно данных», модель не вызывается, ссылок нет."""
    retriever = FakeRetriever([])
    chain = FakeChain()
    agent = RagAgent(retriever, chain, FakeTitleResolver())

    answer, references = await agent.ask("Вопрос?")

    assert answer == NO_CONTEXT_ANSWER
    assert references == []
    assert chain.calls == []  # модель не дёргалась


@pytest.mark.asyncio
async def test_ask_deduplicates_references() -> None:
    """Несколько чанков одной книги — одна ссылка на неё."""
    sha = "a" * 64
    retriever = FakeRetriever([_doc(sha, "чанк 1"), _doc(sha, "чанк 2")])
    chain = FakeChain("ответ")
    agent = RagAgent(retriever, chain, FakeTitleResolver({sha: "Dune"}))

    _, references = await agent.ask("Вопрос?")

    assert references == [{"sha256": sha, "title": "Dune"}]


@pytest.mark.asyncio
async def test_ask_title_missing_is_none() -> None:
    """Название не зарезолвлено (нет в индексе) — title=None, ссылка по sha256."""
    sha = "a" * 64
    retriever = FakeRetriever([_doc(sha)])
    chain = FakeChain("ответ")
    agent = RagAgent(retriever, chain, FakeTitleResolver({}))  # резолвер ничего не знает

    _, references = await agent.ask("Вопрос?")

    assert references == [{"sha256": sha, "title": None}]


def test_format_context_joins_documents() -> None:
    """Контекст — склейка текстов чанков через разделитель."""
    docs = [_doc("a" * 64, "первый"), _doc("b" * 64, "второй")]
    assert format_context(docs) == "первый\n\nвторой"
