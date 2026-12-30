"""Сквозной интеграционный тест book-rag на реальных book-search/Qwen/OpenSearch.

Выполняется только при заданных переменных окружения; иначе пропускается.
Тест использует уникальный ``sha256`` и убирает за собой созданные данные
(точку в Qdrant и документ в OpenSearch).

Сквозной поток:
1. Чанк эмбедится bge-m3 и пишется в Qdrant (как сделал бы book-indexer);
   название книги пишется в OpenSearch (как сделал бы book-catalog).
2. Реальные компоненты book-rag (ретривер -> book-search, Qwen, резолв названий
   -> OpenSearch) отвечают на ``POST /ask``.
3. Сверка: ответ непустой, среди ссылок — книга с ``sha256`` и ``title``.
"""

import asyncio
import hashlib
import os
import uuid

import httpx
import pytest
from opensearchpy import OpenSearch

from book_rag.api import create_app
from book_rag.config import Settings
from book_rag.rag import RagAgent, build_chain, build_llm
from book_rag.retriever import BookSearchRetriever
from book_rag.titles import TitleResolver

_REQUIRED_ENV = (
    "BOOK_SEARCH_URL",
    "OPENSEARCH_URL",
    "OPENSEARCH_USER",
    "OPENSEARCH_PASSWORD",
    "QDRANT_URL",
    "EMBEDDINGS_URL",
)

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        not all(os.environ.get(name) for name in _REQUIRED_ENV),
        reason="Интеграционный тест требует переменные окружения: " + ", ".join(_REQUIRED_ENV),
    ),
]

# Тестовая книга: чанк с различимой темой и вопрос по нему
_CHUNK = "Теория относительности описывает связь между пространством, временем и гравитацией."
_QUESTION = "Что описывает теория относительности?"
_TITLE = "Тестовая книга о физике"
_EMBEDDINGS_MODEL = "BAAI/bge-m3"


async def _embed(embeddings_url: str, text: str) -> list[float]:
    """Эмбеддинг текста через bge-m3 (OpenAI-совместимый API)."""
    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.post(
            f"{embeddings_url}/embeddings",
            json={"model": _EMBEDDINGS_MODEL, "input": [text]},
        )
        response.raise_for_status()
        return response.json()["data"][0]["embedding"]


async def test_end_to_end_ask() -> None:
    """POST /ask -> ответ по содержимому книги + ссылка (sha256 + название)."""
    sha256 = hashlib.sha256(str(uuid.uuid4()).encode()).hexdigest()
    markdown_key = f"markdown/{sha256}.md"
    book_search_url = os.environ["BOOK_SEARCH_URL"]
    qdrant_url = os.environ["QDRANT_URL"]
    embeddings_url = os.environ["EMBEDDINGS_URL"]
    index = os.environ.get("OPENSEARCH_INDEX", "homelib")
    collection = os.environ.get("QDRANT_COLLECTION", "homelib")

    # 1. Чанк -> Qdrant (эмбеддинг bge-m3 + точка с payload как у book-indexer)
    vector = await _embed(embeddings_url, _CHUNK)
    point_id = str(uuid.uuid4())
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.put(
            f"{qdrant_url}/collections/{collection}/points",
            json={
                "points": [
                    {
                        "id": point_id,
                        "vector": vector,
                        "payload": {
                            "sha256": sha256,
                            "text": _CHUNK,
                            "chunk_index": 0,
                            "markdown_s3_key": markdown_key,
                        },
                    }
                ]
            },
        )
        resp.raise_for_status()

    # 2. Название книги -> OpenSearch (как делает book-catalog)
    os_client = OpenSearch(
        hosts=[os.environ["OPENSEARCH_URL"]],
        http_auth=(os.environ["OPENSEARCH_USER"], os.environ["OPENSEARCH_PASSWORD"]),
        verify_certs=False,
    )
    os_client.index(
        index=index,
        id=sha256,
        body={"sha256": sha256, "title": _TITLE, "markdown_s3_key": markdown_key},
    )
    os_client.indices.refresh(index=index)

    settings = Settings(_env_file=None)
    retriever = BookSearchRetriever(book_search_url=book_search_url, top_k=settings.top_k)
    agent = RagAgent(retriever, build_chain(build_llm(settings)), TitleResolver(os_client, index))

    async def _checks():
        return True

    app = create_app(agent, {"book_search": _checks, "model": _checks})
    try:
        # 3. POST /ask с повторами (индексация Qdrant может занять мгновение)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            body = None
            for _ in range(5):
                response = await client.post("/ask", json={"question": _QUESTION})
                assert response.status_code == 200, response.text
                body = response.json()
                if any(ref["sha256"] == sha256 for ref in body["references"]):
                    break
                await asyncio.sleep(1.0)

        # 4. Сверка: ответ непустой, ссылка на книгу с названием
        assert body["answer"], "пустой ответ"
        reference = next((ref for ref in body["references"] if ref["sha256"] == sha256), None)
        assert reference is not None, f"книга {sha256} не среди ссылок: {body['references']}"
        assert reference["title"] == _TITLE
    finally:
        # 5. Уборка: точка в Qdrant и документ в OpenSearch
        async with httpx.AsyncClient(timeout=30.0) as client:
            await client.post(
                f"{qdrant_url}/collections/{collection}/points/delete",
                json={"filter": {"must": [{"key": "sha256", "match": {"value": sha256}}]}},
            )
        try:
            os_client.delete(index=index, id=sha256, ignore=404)
        except Exception:  # noqa: BLE001
            pass
        os_client.close()
        retriever.close()
