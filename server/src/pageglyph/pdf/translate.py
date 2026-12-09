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
) -> tuple[bytes, list[PdfPageResult]]:
    if not data.startswith(b"%PDF"):
        raise PdfError("not a PDF file")
    try:
        import pypdfium2 as pdfium
    except ImportError as exc:  # pragma: no cover
        raise PdfError("pypdfium2 is not installed") from exc
    dpi = dpi or settings.pdf.dpi
    limit = max_pages or settings.pdf.max_pages
    try:
        document = pdfium.PdfDocument(data)
    except Exception as exc:
        raise PdfError(f"cannot open PDF: {exc}") from exc
    page_count = len(document)
    if page_count > limit:
        raise PdfError(f"PDF has {page_count} pages; limit is {limit}")
    results: list[PdfPageResult] = []

    def render(index: int) -> tuple[int, Image.Image]:
        page = document[index]
        scale = dpi / 72.0
        bitmap = page.render(scale=scale)
        image = bitmap.to_pil().convert("RGB")
        if max(image.size) > settings.pdf.max_side:
            ratio = settings.pdf.max_side / max(image.size)
            image = image.resize(
                (max(1, round(image.width * ratio)), max(1, round(image.height * ratio))),
                Image.Resampling.LANCZOS,
            )
        return index, image

    # PDFium objects are not safe to share across rendering threads.  Render
    # sequentially; translation is the dominant cost for typical pages, and a
    # process-based renderer can be added later without changing the API.
    ordered = [render(index)[1] for index in range(page_count)]
    for index, image in enumerate(ordered):
        if cancel_event is not None and cancel_event.is_set():
            from pageglyph.translate.base import TranslationCancelled

            raise TranslationCancelled("PDF translation cancelled")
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
        encoded, media_type = encode_image(translated, fmt="jpeg", quality=settings.image.quality)
        results.append(
            PdfPageResult(
                index=index,
                image=encoded,
                media_type=media_type,
                boxes=len(result.groups),
                elapsed_ms=result.elapsed_ms,
            )
        )
        if progress:
            progress(index + 1, page_count)

    images = [Image.open(io.BytesIO(page.image)).convert("RGB") for page in results]
    output = io.BytesIO()
    if images:
        images[0].save(
            output,
            format="PDF",
            save_all=True,
            append_images=images[1:],
            resolution=float(dpi),
        )
    else:
        raise PdfError("PDF has no pages")
    return output.getvalue(), results


def pdf_page_count(data: bytes) -> int:
    import pypdfium2 as pdfium

    document = pdfium.PdfDocument(data)
    return len(document)
