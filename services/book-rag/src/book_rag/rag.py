"""RAG-цепочка: контекст (чанки книг) + вопрос -> ответ модели Qwen.

Промпт требует отвечать только по предоставленным контексту и не выдумывать;
если контекст пуст — ответ «недостаточно данных» без вызова модели. Ссылки на
источники (sha256 + название) собираются из метаданных чанков; названия
резвятся через TitleResolver (best-effort).
"""

import logging

from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from langchain_openai import ChatOpenAI

logger = logging.getLogger(__name__)

# Ответ при отсутствии релевантного контекста (модель не вызывается)
NO_CONTEXT_ANSWER = "Недостаточно данных по книгам библиотеки для ответа на этот вопрос."

# Промпт: ответ только по контексту, без выдумок
_RAG_PROMPT = ChatPromptTemplate.from_template(
    "Ты — помощник библиотеки homelib. Ответь на вопрос пользователя, опираясь "
    "только на приведённые отрывки из книг. Если ответа в отрывках нет, скажи, "
    "что недостаточно данных. Не выдумывай.\n\n"
    "Отрывки:\n{context}\n\n"
    "Вопрос: {question}\n\n"
    "Ответ:"
)


def build_llm(settings) -> ChatOpenAI:
    """Модель Qwen через OpenAI-совместимый API vLLM."""
    return ChatOpenAI(
        base_url=settings.llm_url,
        api_key=settings.llm_api_key,
        model=settings.llm_model,
        temperature=0.2,
    )


def build_chain(llm):
    """LCEL-цепочка: промпт -> модель -> текст ответа."""
    return _RAG_PROMPT | llm | StrOutputParser()


def format_context(documents) -> str:
    """Склеивает тексты чанков в контекст для промпта."""
    return "\n\n".join(doc.page_content for doc in documents)


class RagAgent:
    """RAG-агент: вопрос -> ретрив чанков -> генерация ответа + ссылки."""

    def __init__(self, retriever, chain, title_resolver, callbacks=None):
        self._retriever = retriever
        self._chain = chain
        self._title_resolver = title_resolver
        # LangChain-колбэки (например, Langfuse CallbackHandler) для трассировки;
        # пустой список — трассировка выключена
        self._callbacks = callbacks or []

    async def ask(self, question: str) -> tuple[str, list[dict]]:
        """Отвечает на вопрос; возвращает (ответ, ссылки на книги)."""
        documents = await self._retriever.ainvoke(question)
        if not documents:
            # Нет контекста — не вызываем модель, не выдумываем
            return NO_CONTEXT_ANSWER, []
        answer = await self._chain.ainvoke(
            {"context": format_context(documents), "question": question},
            config={"callbacks": self._callbacks},
        )
        references = await self._build_references(documents)
        return answer, references

    async def _build_references(self, documents) -> list[dict]:
        """Уникальные источники (sha256 + title) по чанкам, из которых взят контекст."""
        sha256s = list({doc.metadata["sha256"] for doc in documents})
        titles = await self._title_resolver.resolve(sha256s)
        references: list[dict] = []
        seen: set[str] = set()
        for doc in documents:
            sha256 = doc.metadata["sha256"]
            if sha256 not in seen:
                seen.add(sha256)
                references.append({"sha256": sha256, "title": titles.get(sha256)})
        return references
