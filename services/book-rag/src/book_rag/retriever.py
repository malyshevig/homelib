"""Ретривер контекста: релевантные чанки книг через сервис book-search.

Кастомный LangChain ``BaseRetriever``: по вопросу вызывает
``POST {BOOK_SEARCH_URL}/search {query, top_k}`` и превращает чанки в
``Document`` (текст чанка + metadata: sha256, markdown_s3_key). Синхронный
``_get_relevant_documents`` выполняется в потоке для асинхронного пути
(``ainvoke``) штатным механизмом ``BaseRetriever``.
"""

import httpx
from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever
from pydantic import PrivateAttr


class BookSearchRetriever(BaseRetriever):
    """Ретривер книг через book-search (Qdrant)."""

    book_search_url: str
    top_k: int = 5

    # httpx-клиент; создаётся при инициализации, в тестах подменяется
    _client: httpx.Client = PrivateAttr(default=None)

    def model_post_init(self, __context) -> None:
        if self._client is None:
            self._client = httpx.Client(timeout=10.0)

    def _get_relevant_documents(self, query: str, *, run_manager) -> list[Document]:
        """Запрашивает book-search и возвращает чанки как Documents."""
        response = self._client.post(
            f"{self.book_search_url}/search",
            json={"query": query, "top_k": self.top_k},
        )
        response.raise_for_status()
        return [
            Document(
                page_content=chunk["text"],
                metadata={
                    "sha256": chunk["sha256"],
                    "markdown_s3_key": chunk.get("markdown_s3_key"),
                },
            )
            for chunk in response.json()
        ]

    def close(self) -> None:
        """Закрывает httpx-клиент."""
        if self._client is not None:
            self._client.close()
