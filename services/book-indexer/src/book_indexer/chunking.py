"""Разбиение Markdown на чанки по размеру с перекрытием (overlap).

Текст сначала делится на абзацы (пустые строки), затем абзацы укладываются
в чанки по ``chunk_size`` символов; абзац длиннее ``chunk_size`` режется на
куски с перекрытием ``chunk_overlap``. Символьный подход с запасом удерживает
чанки в лимите токенов bge-m3 (``max_model_len`` 8192) без токенайзера.
"""

import re

# Абзац отделяется от соседнего одной или несколькими пустыми строками
_PARAGRAPH_SPLIT = re.compile(r"\n\s*\n")


def split_into_chunks(
    text: str, chunk_size: int = 2000, chunk_overlap: int = 300
) -> list[str]:
    """Разбивает текст на чанки по размеру с перекрытием.

    Короткий текст (короче ``chunk_size``) образует один чанк; пустой текст
    даёт пустой список. Каждый чанк не длиннее ``chunk_size`` символов.
    """
    if chunk_size <= 0:
        raise ValueError("chunk_size должен быть положительным")
    if not 0 <= chunk_overlap < chunk_size:
        raise ValueError("chunk_overlap должен быть в диапазоне [0, chunk_size)")

    chunks: list[str] = []
    current = ""
    for paragraph in _split_paragraphs(text):
        if len(paragraph) > chunk_size:
            # Длинный абзац: завершаем текущий чанк и режем абзац с overlap
            if current:
                chunks.append(current)
                current = ""
            chunks.extend(_split_long_paragraph(paragraph, chunk_size, chunk_overlap))
            continue
        candidate = f"{current}\n\n{paragraph}" if current else paragraph
        if len(candidate) <= chunk_size:
            current = candidate
        else:
            chunks.append(current)
            current = paragraph
    if current:
        chunks.append(current)
    return chunks


def _split_paragraphs(text: str) -> list[str]:
    """Делит текст на непустые абзацы, убирая краевые пробелы."""
    return [part.strip() for part in _PARAGRAPH_SPLIT.split(text) if part.strip()]


def _split_long_paragraph(
    paragraph: str, chunk_size: int, chunk_overlap: int
) -> list[str]:
    """Режет длинный абзац на куски по ``chunk_size`` с перекрытием.

    Каждый следующий кусок начинается с последних ``chunk_overlap`` символов
    предыдущего; если хвост абзаца уже исчерпан, дублирующего куска нет.
    """
    step = chunk_size - chunk_overlap
    pieces: list[str] = []
    start = 0
    while start < len(paragraph):
        pieces.append(paragraph[start : start + chunk_size])
        if start + chunk_size >= len(paragraph):
            break
        start += step
    return pieces
