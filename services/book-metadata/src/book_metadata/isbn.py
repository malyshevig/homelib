"""Извлечение ISBN из Markdown.

Поиск кандидатов ISBN-13/ISBN-10 в тексте, валидация контрольной суммы
(``isbnlib.is_isbn13``/``is_isbn10``) и нормализация (``isbnlib.canonical``).
Берётся первый корректный ISBN в порядке появления в тексте либо ``None``.

Получение метаданных по ISBN вынесено в REST-клиент
(:mod:`book_metadata.metadata_client`).
"""

import re

import isbnlib

# Кандидат ISBN-10: 10–13 символов из цифр/X/дефисов с границами, чтобы не
# цеплять подстроки более длинных числовых последовательностей
_ISBN10_RE = re.compile(r"(?<![\dXx])[\dXx-]{10,13}(?![\dXx])")


def backoff(attempt: int) -> float:
    """Экспоненциальная задержка между попытками с ограничением сверху."""
    return min(2.0**attempt, 60.0)


def extract_isbn(text: str | None) -> str | None:
    """Возвращает первый корректный ISBN-13/ISBN-10 из текста или ``None``.

    Кандидаты ищутся шаблонами isbnlib (ISBN-13) и собственным (ISBN-10),
    проверяются по контрольной сумме и нормализуются через ``canonical``.
    """
    if not text:
        return None
    candidates: list[tuple[int, str]] = []
    for match in isbnlib.RE_ISBN13.finditer(text):
        candidates.append((match.start(), match.group(0)))
    for match in _ISBN10_RE.finditer(text):
        candidates.append((match.start(), match.group(0)))
    # Первый корректный ISBN в порядке появления в тексте
    for _, candidate in sorted(candidates, key=lambda item: item[0]):
        if isbnlib.is_isbn13(candidate) or isbnlib.is_isbn10(candidate):
            return isbnlib.canonical(candidate)
    return None