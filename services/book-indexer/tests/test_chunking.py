"""Тесты разбиения Markdown на чанки: длина, overlap, краевые случаи."""

import pytest

from book_indexer.chunking import split_into_chunks


def test_short_text_is_single_chunk() -> None:
    """Текст короче размера чанка образует один чанк целиком."""
    text = "Короткая книга.\n\nОдин абзац."
    chunks = split_into_chunks(text, chunk_size=100, chunk_overlap=10)
    assert chunks == [text]


def test_empty_text_has_no_chunks() -> None:
    """Пустой текст (и текст из пробелов) не даёт чанков."""
    assert split_into_chunks("", chunk_size=100, chunk_overlap=10) == []
    assert split_into_chunks("  \n\n  ", chunk_size=100, chunk_overlap=10) == []


def test_paragraphs_are_packed_into_chunks() -> None:
    """Абзацы укладываются в чанки и не превышают chunk_size."""
    paragraphs = [f"Абзац номер {i}. " + "x" * 50 for i in range(10)]
    text = "\n\n".join(paragraphs)
    chunks = split_into_chunks(text, chunk_size=200, chunk_overlap=0)
    assert chunks, "чанки должны появиться"
    assert all(len(chunk) <= 200 for chunk in chunks)
    # Соседние чанки склеены из абзацев через разделитель абзацев
    assert all("\n\n" in chunk for chunk in chunks[:-1])


def test_long_text_all_chunks_within_limit() -> None:
    """Длинный текст разбивается на чанки в пределах chunk_size."""
    text = "\n\n".join("Слово " * 100 for _ in range(20))
    chunks = split_into_chunks(text, chunk_size=500, chunk_overlap=50)
    assert len(chunks) > 1
    assert all(0 < len(chunk) <= 500 for chunk in chunks)


def test_long_paragraph_is_split_with_overlap() -> None:
    """Длинный абзац режется на куски с перекрытием chunk_overlap."""
    paragraph = "".join(chr(ord("a") + i % 26) for i in range(1000))
    chunks = split_into_chunks(paragraph, chunk_size=300, chunk_overlap=100)
    assert len(chunks) > 1
    assert all(len(chunk) <= 300 for chunk in chunks)
    # Соседние куски перекрываются: хвост предыдущего — начало следующего
    for previous, following in zip(chunks, chunks[1:]):
        assert previous[-100:] == following[:100]


def test_long_paragraph_without_overlap() -> None:
    """При overlap=0 куски длинного абзаца не пересекаются."""
    paragraph = "x" * 950
    chunks = split_into_chunks(paragraph, chunk_size=300, chunk_overlap=0)
    assert chunks == ["x" * 300, "x" * 300, "x" * 300, "x" * 50]


def test_long_paragraph_flushes_current_chunk() -> None:
    """Длинный абзац не смешивается с предыдущими короткими абзацами."""
    text = "Короткий абзац.\n\n" + "y" * 700
    chunks = split_into_chunks(text, chunk_size=300, chunk_overlap=100)
    assert chunks[0] == "Короткий абзац."
    assert all("y" in chunk for chunk in chunks[1:])


@pytest.mark.parametrize(
    ("chunk_size", "chunk_overlap"),
    [(0, 0), (-1, 0), (100, 100), (100, 150)],
)
def test_invalid_parameters_raise(chunk_size: int, chunk_overlap: int) -> None:
    """Некорректные размеры чанка или overlap — ошибка."""
    with pytest.raises(ValueError):
        split_into_chunks("текст", chunk_size=chunk_size, chunk_overlap=chunk_overlap)
