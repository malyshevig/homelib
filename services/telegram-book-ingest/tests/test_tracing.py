"""Юнит-тесты модуля трассировки: распространение контекста и настройка."""

import pytest
from opentelemetry import trace
from opentelemetry.context import Context
from opentelemetry.sdk.trace import TracerProvider

from telegram_book_ingest.tracing import (
    SHA256_ATTRIBUTE,
    extract_context,
    inject_trace_headers,
    set_span_attribute,
    setup_tracing,
)


@pytest.fixture
def tracer():
    """Локальный трейсер (не глобальный провайдер) для создания спанов."""
    return TracerProvider().get_tracer("test")


# --- распространение контекста (inject/extract) ------------------------------


def test_inject_adds_traceparent(tracer) -> None:
    """Внутри спана inject добавляет заголовок traceparent."""
    with tracer.start_as_current_span("op"):
        headers = inject_trace_headers({})

    assert "traceparent" in headers
    # Формат W3C: версия-trace_id-span_id-flags
    assert headers["traceparent"].startswith("00-")


def test_inject_extract_roundtrip_preserves_trace_id(tracer) -> None:
    """inject → extract сохраняет trace_id (сквозная трасса по книге)."""
    with tracer.start_as_current_span("root") as span:
        headers = inject_trace_headers({})
        ctx = extract_context(headers)

        extracted = trace.get_current_span(ctx)
        assert extracted.get_span_context().trace_id == span.get_span_context().trace_id
        # Извлечённый спан — удалённый (пришёл из заголовков сообщения)
        assert extracted.get_span_context().is_remote


def test_extract_normalizes_header_keys(tracer) -> None:
    """Ключи заголовков в верхнем регистре нормализуются к нижнему."""
    with tracer.start_as_current_span("root") as span:
        headers = inject_trace_headers({})
        upper = {key.upper(): value for key, value in headers.items()}
        ctx = extract_context(upper)

        extracted = trace.get_current_span(ctx)
        assert extracted.get_span_context().trace_id == span.get_span_context().trace_id


def test_extract_decodes_bytes_values(tracer) -> None:
    """Байтовые значения заголовков декодируются в строку."""
    with tracer.start_as_current_span("root") as span:
        headers = inject_trace_headers({})
        as_bytes = {key: value.encode("utf-8") for key, value in headers.items()}
        ctx = extract_context(as_bytes)

        extracted = trace.get_current_span(ctx)
        assert extracted.get_span_context().trace_id == span.get_span_context().trace_id


def test_extract_without_headers_returns_context() -> None:
    """extract(None)/extract({}) не падает и возвращает контекст."""
    assert isinstance(extract_context(None), Context)
    assert isinstance(extract_context({}), Context)


# --- атрибуты спана ----------------------------------------------------------


def test_set_span_attribute_sets_on_current_span(tracer) -> None:
    """set_span_attribute пишет атрибут на текущий спан."""
    with tracer.start_as_current_span("op") as span:
        set_span_attribute(SHA256_ATTRIBUTE, "abc123")

        assert span.attributes[SHA256_ATTRIBUTE] == "abc123"


def test_set_span_attribute_noop_outside_span() -> None:
    """Вне спана set_span_attribute — no-op (не бросает исключений)."""
    set_span_attribute(SHA256_ATTRIBUTE, "abc123")  # не должно упасть


# --- настройка провайдера ----------------------------------------------------


def test_setup_tracing_enabled_sets_provider(monkeypatch) -> None:
    """setup_tracing(enabled=True) устанавливает TracerProvider с OTLP-экспортом."""
    captured = {}

    def fake_set(provider):
        captured["provider"] = provider

    monkeypatch.setattr("opentelemetry.trace.set_tracer_provider", fake_set)

    setup_tracing("book-converter", "http://localhost:4318/v1/traces", enabled=True)

    assert isinstance(captured["provider"], TracerProvider)


def test_setup_tracing_disabled_does_not_set_provider(monkeypatch) -> None:
    """setup_tracing(enabled=False) не устанавливает провайдер (no-op)."""
    called = []
    monkeypatch.setattr(
        "opentelemetry.trace.set_tracer_provider", lambda p: called.append(p)
    )

    setup_tracing("book-converter", "http://localhost:4318/v1/traces", enabled=False)

    assert not called