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

# Цепочка сервисов метаданных (fallback): пробуются по порядку. Open Library —
# основной (стабилен, не требует квот); wiki и Google Books ('goob', часто 429) —
# запасные для книг, отсутствующих в Open Library.
DEFAULT_METADATA_SERVICES = ("openl", "wiki", "goob")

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
    services: tuple[str, ...] = DEFAULT_METADATA_SERVICES,
    max_attempts: int = 5,
    sleep=time.sleep,
) -> tuple[dict, str] | None:
    """Возвращает ``(метаданные, имя сервиса)`` или ``None``, если не найдены.

    Сервисы пробуются по порядку (fallback): пустой ответ («ISBN не найден»)
    или сетевой сбой одного сервиса — переход к следующему.

    Итог после обхода всей цепочки:
    - хотя бы один сервис вернул данные — ``(meta, service)``;
    - хотя бы один сервис ответил «не найдено» (но данных нигде нет) — ``None``
      (пропуск без повторов, чтобы не топить DLQ из-за 429 у запасных сервисов);
    - все сервисы упали с сетевыми ошибками — пробрасываем последнюю ошибку,
      чтобы верхний слой (RabbitMQ) повторил обработку.
    """
    last_error: Exception | None = None
    any_responded = False
    for service in services:
        try:
            meta = _fetch_from_service(
                isbn, service, max_attempts=max_attempts, sleep=sleep
            )
        except Exception as exc:  # noqa: BLE001 — сбой сервиса = переход к следующему
            last_error = exc
            continue
        any_responded = True
        if meta:
            return meta, service
    if any_responded:
        return None
    if last_error is not None:
        raise last_error
    return None  # недостижимо: либо ответ был, либо ошибка


def _fetch_from_service(
    isbn: str, service: str, *, max_attempts: int, sleep
) -> dict | None:
    """Запрашивает один сервис с повторами при сетевых сбоях и backoff.

    Пустой ответ (ISBN не найден в этом сервисе) — ``None`` без повторов;
    сетевой сбой ретраится в пределах ``max_attempts``, затем пробрасывается.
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
        return None  # пустой ответ без ошибки: ISBN не найден в этом сервисе
    return None
