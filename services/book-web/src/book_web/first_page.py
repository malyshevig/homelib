"""Рендер первой страницы книги.

Для PDF: скачать оригинал из S3 и отрендерить первую страницу в PNG через
PyMuPDF (``fitz``). Для форматов, отличных от PDF, — ``None`` (вызывающий
отдаёт заглушку или обложку). Тяжёлые операции (скачивание и рендер) вынесены
в поток, чтобы не блокировать event loop.
"""

import asyncio
import logging

import pymupdf as fitz  # PyMuPDF (fitz-API устарел; pymupdf — актуальный импорт)

logger = logging.getLogger(__name__)

# Кэш заглушки для не-PDF форматов (генерируется один раз)
_PLACEHOLDER: bytes | None = None


def placeholder_png() -> bytes:
    """Простая заглушка «превью недоступно» для форматов, отличных от PDF."""
    global _PLACEHOLDER
    if _PLACEHOLDER is None:
        doc = fitz.open()
        page = doc.new_page()
        page.insert_text((72, 72), "Превью недоступно")
        _PLACEHOLDER = page.get_pixmap().tobytes("png")
        doc.close()
    return _PLACEHOLDER


def is_pdf(s3_key: str, mime_type: str | None) -> bool:
    """Оригинал — PDF (по MIME-типу или расширению ключа)."""
    return mime_type == "application/pdf" or s3_key.lower().endswith(".pdf")


class FirstPageRenderer:
    """Рендер первой страницы PDF из оригинала в S3."""

    def __init__(self, s3_client, bucket: str):
        self._s3 = s3_client
        self._bucket = bucket

    async def get_first_page(self, s3_key: str, mime_type: str | None) -> bytes | None:
        """PNG первой страницы для PDF; ``None`` для не-PDF форматов."""
        if not is_pdf(s3_key, mime_type):
            return None
        pdf_bytes = await asyncio.to_thread(self._download, s3_key)
        return await asyncio.to_thread(self._render, pdf_bytes)

    def _download(self, s3_key: str) -> bytes:
        """Скачивает оригинал из S3 в память (синхронный boto3)."""
        obj = self._s3.get_object(Bucket=self._bucket, Key=s3_key)
        return obj["Body"].read()

    @staticmethod
    def _render(pdf_bytes: bytes) -> bytes:
        """Рендерит первую страницу PDF в PNG (CPU-тяжёлый, вызывается в потоке)."""
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        try:
            page = doc[0]
            pixmap = page.get_pixmap()
            return pixmap.tobytes("png")
        finally:
            doc.close()
