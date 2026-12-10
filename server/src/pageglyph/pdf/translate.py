"""Scanned-PDF translation using PDFium (Apache-2.0/BSD) rendering."""

from __future__ import annotations

import io
import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from PIL import Image

from pageglyph.config import Settings
from pageglyph.core.pipeline import Pipeline
from pageglyph.image.io import DecodedImage, encode_image

log = logging.getLogger(__name__)

#: PDFium is not safe to use from multiple threads, even for separate documents.
_PDFIUM_LOCK = threading.Lock()


class PdfError(ValueError):
    pass


@dataclass
class PdfPageResult:
    index: int
    image: bytes
    media_type: str
    boxes: int
    elapsed_ms: float


def translate_pdf(
    data: bytes,
    pipeline: Pipeline,
    settings: Settings,
    *,
    source_lang: str = "auto",
    target_lang: str = "",
    dpi: int | None = None,
    max_pages: int | None = None,
    progress: Callable[[int, int], None] | None = None,
    on_details: Callable[[dict[str, Any]], None] | None = None,
    cancel_event: threading.Event | None = None,
    completed_pages: dict[int, PdfPageResult] | None = None,
    on_page: Callable[[PdfPageResult], None] | None = None,
) -> tuple[bytes, list[PdfPageResult]]:
    if not data.startswith(b"%PDF"):
        raise PdfError("not a PDF file")
    try:
        import pypdfium2 as pdfium
    except ImportError as exc:  # pragma: no cover
        raise PdfError("pypdfium2 is not installed") from exc
    dpi = int(dpi or settings.pdf.dpi)
    if not 36 <= dpi <= 600:
        raise PdfError("dpi must be between 36 and 600")
    limit = max_pages or settings.pdf.max_pages
    try:
        with _PDFIUM_LOCK:
            document = pdfium.PdfDocument(data)
            page_count = len(document)
    except Exception as exc:
        raise PdfError(f"cannot open PDF: {exc}") from exc
    if page_count > limit:
        with _PDFIUM_LOCK:
            document.close()
        raise PdfError(f"PDF has {page_count} pages; limit is {limit}")
    results: list[PdfPageResult] = []
    scale = dpi / 72.0

    def render(index: int) -> Image.Image:
        with _PDFIUM_LOCK:
            page = document[index]
            width, height = page.get_size()
            pixels = max(1, round(width * scale)) * max(1, round(height * scale))
            if pixels > settings.pdf.max_pixels:
                raise PdfError(
                    f"page {index + 1} renders to {pixels} pixels; "
                    f"limit is {settings.pdf.max_pixels} (lower pdf.dpi)"
                )
            bitmap = page.render(scale=scale)
            image = bitmap.to_pil().convert("RGB")
        if max(image.size) > settings.pdf.max_side:
            ratio = settings.pdf.max_side / max(image.size)
            image = image.resize(
                (max(1, round(image.width * ratio)), max(1, round(image.height * ratio))),
                Image.Resampling.LANCZOS,
            )
        return image

    # PDFium is serialised through _PDFIUM_LOCK, and pages are rendered one at a
    # time so a long document does not hold every full-resolution bitmap.
    try:
        for index in range(page_count):
            if cancel_event is not None and cancel_event.is_set():
                from pageglyph.translate.base import TranslationCancelled

                raise TranslationCancelled("PDF translation cancelled")
            if completed_pages is not None and index in completed_pages:
                results.append(completed_pages[index])
                if progress:
                    progress(index + 1, page_count)
                continue
            image = render(index)
            decoded = DecodedImage(
                image=image,
                raw=b"",
                media_type="image/png",
                width=image.width,
                height=image.height,
            )
            page_details = None
            if on_details:

                def page_details(payload: dict[str, Any], page_index: int = index) -> None:
                    on_details({**payload, "page": page_index + 1, "pages": page_count})

            result = pipeline.translate_image(
                decoded,
                source_lang=source_lang,
                target_lang=target_lang,
                without_image=False,
                on_details=page_details,
                cancel_event=cancel_event,
            )
            translated = Image.open(io.BytesIO(result.image)).convert("RGB")
            encoded, media_type = encode_image(
                translated, fmt="jpeg", quality=settings.image.quality
            )
            page_result = PdfPageResult(
                index=index,
                image=encoded,
                media_type=media_type,
                boxes=len(result.groups),
                elapsed_ms=result.elapsed_ms,
            )
            results.append(page_result)
            if on_page is not None:
                on_page(page_result)
            if progress:
                progress(index + 1, page_count)
    finally:
        with _PDFIUM_LOCK:
            document.close()

    if not results:
        raise PdfError("PDF has no pages")
    output = io.BytesIO()
    with _PDFIUM_LOCK:
        merged = pdfium.PdfDocument.new()
        try:
            for page in results:
                with Image.open(io.BytesIO(page.image)) as translated:
                    single = io.BytesIO()
                    translated.convert("RGB").save(single, format="PDF", resolution=float(dpi))
                source_pdf = pdfium.PdfDocument(single.getvalue())
                try:
                    merged.import_pages(source_pdf, index=len(merged))
                finally:
                    source_pdf.close()
            merged.save(output)
        finally:
            merged.close()
    return output.getvalue(), results


def pdf_page_count(data: bytes) -> int:
    import pypdfium2 as pdfium

    with _PDFIUM_LOCK:
        document = pdfium.PdfDocument(data)
        try:
            return len(document)
        finally:
            document.close()
