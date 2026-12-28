"""Извлечение ISBN из Markdown и получение метаданных через isbnlib.

Извлечение: поиск кандидатов ISBN-13/ISBN-10 в тексте, валидация контрольной
суммы (``isbnlib.is_isbn13``/``is_isbn10``) и нормализация
(``isbnlib.canonical``). Берётся первый корректный ISBN в порядке появления
в тексте либо ``None``.

Метаданные: ``isbnlib.meta`` с повторами и экспоненциальным backoff при
сетевых сбоях и ограничении частоты (429). Пустой ответ (ISBN не найден) —
не ошибка, а пропуск; ошибка после исчерпания попыток пробрасывается наверх
(слой RabbitMQ решает, отправлять ли сообщение в DLQ).
"""

import re
import time

import isbnlib

# Сервис метаданных по умолчанию: Open Library — стабилен и не требует квот
# (Google Books 'goob' чаще отвечает 429). Переопределяется настройкой.
DEFAULT_METADATA_SERVICE = "openl"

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


def fetch_metadata(
    isbn: str,
    *,
    service: str = DEFAULT_METADATA_SERVICE,
    max_attempts: int = 5,
    sleep=time.sleep,
) -> dict | None:
    """Возвращает метаданные книги по ISBN или ``None``, если не найдены.

    При сетевом сбое / ограничении частоты повторяет попытку с backoff в
    пределах ``max_attempts``; после исчерпания попыток пробрасывает ошибку.
    Пустой ответ веб-сервиса (ISBN не найден) — ``None`` без повторов.
    """
    for attempt in range(1, max_attempts + 1):
        try:
            meta = isbnlib.meta(isbn, service=service)
        except Exception:  # noqa: BLE001 — сбой сети/сервиса = повод для повтора
            if attempt >= max_attempts:
                raise
            sleep(backoff(attempt))
            continue
        if meta:
            return meta
        # Пустой ответ без ошибки: ISBN не найден в сервисах — пропуск
        return None
    return None  # недостижимо: цикл либо возвращает, либо бросает
