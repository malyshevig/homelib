"""Распределённая трассировка конвейера (OpenTelemetry → Jaeger).

Модуль настраивает глобальный ``TracerProvider`` с OTLP-экспортом и
предоставляет распространение контекста трассировки через заголовки
сообщений RabbitMQ: продюсер внедряет текущий контекст в заголовки
(``inject_trace_headers``), консьюмер извлекает его и продолжает трассу
(``extract_context``) — стандарт W3C Trace Context.

Трассировка best-effort: ``BatchSpanProcessor`` экспортирует спаны в фоне и
не влияет на обработку сообщений; при выключенной трассировке провайдер
остаётся no-op (спаны не создаются и не экспортируются).
"""

import logging

from opentelemetry import trace
from opentelemetry.context import Context
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.propagate import extract, inject
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

logger = logging.getLogger(__name__)

# Атрибут SHA-256 книги в спанах (позволяет фильтровать трассы по книге)
SHA256_ATTRIBUTE = "book.sha256"


def setup_tracing(service_name: str, endpoint: str, enabled: bool = True) -> None:
    """Настраивает глобальный ``TracerProvider`` с OTLP-экспортом в Jaeger.

    При ``enabled=False`` провайдер не устанавливается (остаётся no-op):
    спаны не создаются и не экспортируются. Вызывается один раз при старте
    сервиса; повторная установка глобального провайдера игнорируется OTel.
    """
    if not enabled:
        logger.info("Трассировка выключена (TRACING_ENABLED=false)")
        return
    resource = Resource.create({"service.name": service_name})
    provider = TracerProvider(resource=resource)
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint)))
    trace.set_tracer_provider(provider)
    logger.info("Трассировка включена: OTLP-эндпоинт %s", endpoint)


def get_tracer(name: str = __name__):
    """Возвращает трейсер из текущего глобального провайдера."""
    return trace.get_tracer(name)


def inject_trace_headers(headers: dict) -> dict:
    """Внедряет текущий контекст трассировки в заголовки сообщения RabbitMQ.

    Дополняет словарь ``headers`` полями ``traceparent``/``tracestate``
    (W3C Trace Context); затем его передают в ``exchange.publish(...,
    headers=...)``. Возвращает тот же словарь для удобства.
    """
    inject(headers)
    return headers


def extract_context(headers) -> Context:
    """Извлекает контекст трассировки из заголовков сообщения RabbitMQ.

    Ключи заголовков нормализуются к нижнему регистру, байтовые значения —
    к строке, чтобы ``traceparent`` читался независимо от регистра и типа,
    в котором брокер вернул заголовки. Без контекста в заголовках возвращается
    текущий (пустой) контекст — тогда спан станет корневым.
    """
    carrier = {
        str(key).lower(): value.decode("utf-8", "replace")
        if isinstance(value, bytes)
        else value
        for key, value in (headers or {}).items()
    }
    return extract(carrier)


def set_span_attribute(key: str, value) -> None:
    """Добавляет атрибут к текущему спану, если он существует и пишется.

    Безопасен вне спана (no-op): не бросает исключений, что важно для
    гарантии best-effort.
    """
    span = trace.get_current_span()
    if span is not None and span.is_recording():
        span.set_attribute(key, value)