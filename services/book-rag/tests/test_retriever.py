"""Тесты ретривера book-search с подменой транспорта."""

import json

import httpx
import pytest

from book_rag.retriever import BookSearchRetriever


def _retriever(handler) -> BookSearchRetriever:
    """Ретривер с mock-транспортом (синхронный клиент подменяется)."""
    retriever = BookSearchRetriever(book_search_url="http://book-search", top_k=3)
    retriever._client = httpx.Client(transport=httpx.MockTransport(handler))
    return retriever


def test_retriever_returns_documents() -> None:
    """Чанки превращаются в Documents; запрос уходит с query и top_k."""
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json=[{"text": "чанк книги", "sha256": "a" * 64, "markdown_s3_key": "markdown/a.md"}],
        )

    docs = _retriever(handler).invoke("вопрос")

    assert len(docs) == 1
    assert docs[0].page_content == "чанк книги"
    assert docs[0].metadata["sha256"] == "a" * 64
    assert docs[0].metadata["markdown_s3_key"] == "markdown/a.md"
    assert captured["url"] == "http://book-search/search"
    assert captured["body"] == {"query": "вопрос", "top_k": 3}


def test_retriever_empty_results() -> None:
    """Пустой ответ book-search — пустой список документов."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=[])

    assert _retriever(handler).invoke("вопрос") == []


def test_retriever_network_error_raises() -> None:
    """Сетевой сбой book-search пробрасывается (вызовет 502 в API)."""

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("book-search недоступен", request=request)

    with pytest.raises(httpx.ConnectError):
        _retriever(handler).invoke("вопрос")


def test_retriever_http_error_raises() -> None:
    """Ошибка 5xx от book-search пробрасывается."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500)

    with pytest.raises(httpx.HTTPStatusError):
        _retriever(handler).invoke("вопрос")
