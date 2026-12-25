"""REST API endpoints for manga translation pipeline.

P0 endpoints:
- POST /api/manga/translate - Full manga page translation
- GET/PUT /api/manga/edit/{page_id} - Manual edit API for OCR/translation
- POST /api/manga/glossary - Glossary management
- GET /api/manga/memory/stats - Translation memory statistics
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, File, Form, UploadFile
from pydantic import BaseModel, Field

from pageglyph.api.deps import get_pipeline, get_settings
from pageglyph.config import Settings
from pageglyph.core.pipeline import Pipeline
from pageglyph.manga.bubbles import BubbleBackend
from pageglyph.manga.memory import GlossaryStore, TranslationMemory

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/manga", tags=["manga"])


# --- Request/Response Models ---


class GlossaryTermRequest(BaseModel):
    source: str
    target: str
    source_lang: str = "ja"
    target_lang: str = "en"
    category: str = ""
    series_id: str = ""
    notes: str = ""
    priority: int = 0


class GlossaryTermResponse(BaseModel):
    id: int
    source: str
    target: str
    source_lang: str
    target_lang: str
    category: str
    series_id: str
    notes: str
    priority: int


class EditSegmentRequest(BaseModel):
    """Manual edit for an OCR or translation segment."""

    segment_id: str
    text: str | None = None  # Edit OCR text
    target: str | None = None  # Edit translation
    rect: dict[str, int] | None = None  # Adjust bounding box
    text_type: str | None = None  # Override classification


class EditPageRequest(BaseModel):
    """Batch edit request for a page."""

    page_id: str
    edits: list[EditSegmentRequest]


class TranslateMangaRequest(BaseModel):
    source_lang: str = "auto"
    target_lang: str = "en"
    series_id: str = ""
    chapter_id: str = ""
    use_memory: bool = True
    use_glossary: bool = True


class TranslateMangaResponse(BaseModel):
    page_id: str
    bubbles: list[dict[str, Any]]
    segments: list[dict[str, Any]]
    image_base64: str = ""
    timings: dict[str, float] = Field(default_factory=dict)


# --- Endpoints ---


@router.post("/translate")
async def translate_manga_page(
    file: UploadFile = File(...),
    source_lang: str = Form("auto"),
    target_lang: str = Form("en"),
    series_id: str = Form(""),
    chapter_id: str = Form(""),
    pipeline: Pipeline = Depends(get_pipeline),
    settings: Settings = Depends(get_settings),
) -> TranslateMangaResponse:
    """Translate a manga page with bubble detection and text classification."""
    import base64
    import time
    import uuid

    from pageglyph.image.io import decode_image
    from pageglyph.manga.bubbles import BubbleDetector
    from pageglyph.manga.classifier import TextTypeClassifier

    started = time.perf_counter()
    page_id = str(uuid.uuid4())[:8]

    # Read and decode image
    contents = await file.read()
    decoded = decode_image(contents)

    # Detect panels first
    from pageglyph.image.panels import detect_panels

    panels = detect_panels(decoded.image)

    # Detect bubbles
    detector = BubbleDetector(BubbleBackend.OPENCV)
    bubbles = detector.detect(decoded.image, panels=panels)

    # Run standard OCR + translation pipeline
    result = pipeline.translate_image(
        decoded,
        source_lang=source_lang,
        target_lang=target_lang,
        series_id=series_id,
    )

    # Classify text types
    classifier = TextTypeClassifier(
        page_width=decoded.width,
        page_height=decoded.height,
    )
    classifications = classifier.classify_batch(result.lines)

    # Build response segments
    segments = []
    for i, line in enumerate(result.lines):
        cls = classifications[i] if i < len(classifications) else None
        segments.append(
            {
                "id": f"seg-{i}",
                "text": line.text,
                "target": line.target,
                "geometry": line.rect.to_dict(),
                "direction": line.direction,
                "textType": cls.text_type.value if cls else "unknown",
                "classificationConfidence": cls.confidence if cls else 0.0,
            }
        )

    elapsed = (time.perf_counter() - started) * 1000

    image_b64 = ""
    if result.image:
        image_b64 = base64.b64encode(result.image).decode("ascii")

    return TranslateMangaResponse(
        page_id=page_id,
        bubbles=[b.to_dict() for b in bubbles],
        segments=segments,
        image_base64=image_b64,
        timings={
            "total_ms": round(elapsed, 1),
            **result.timings,
        },
    )


@router.put("/edit/{page_id}")
async def edit_page_segments(
    page_id: str,
    request: EditPageRequest,
    pipeline: Pipeline = Depends(get_pipeline),
) -> dict[str, Any]:
    """Apply manual edits to OCR/translation results.

    Edits are applied to the pipeline's cache for subsequent requests.
    """
    applied = 0
    errors = []

    for edit in request.edits:
        try:
            # Store edit in cache with special prefix
            edit_data = {
                "text": edit.text,
                "target": edit.target,
                "rect": edit.rect,
                "textType": edit.text_type,
            }
            # Cache the edit (using translation cache as storage)
            pipeline.cache.put_translations(
                "manual_edit",
                page_id,
                "",
                "",
                {edit.segment_id: str(edit_data)},
            )
            applied += 1
        except Exception as e:
            errors.append({"segment_id": edit.segment_id, "error": str(e)})

    return {
        "page_id": page_id,
        "applied": applied,
        "errors": errors,
    }


@router.get("/edit/{page_id}")
async def get_page_edits(
    page_id: str,
    pipeline: Pipeline = Depends(get_pipeline),
) -> dict[str, Any]:
    """Retrieve stored edits for a page."""
    # Query cache for edits
    edits = pipeline.cache.get_translations(
        "manual_edit",
        page_id,
        "",
        "",
        [],
    )
    return {"page_id": page_id, "edits": edits}


@router.post("/glossary")
async def add_glossary_term(
    request: GlossaryTermRequest,
    settings: Settings = Depends(get_settings),
) -> GlossaryTermResponse:
    """Add or update a glossary term."""
    db_path = settings.home / "manga_memory.db"
    store = GlossaryStore(db_path)
    term_id = store.add_term(
        request.source,
        request.target,
        source_lang=request.source_lang,
        target_lang=request.target_lang,
        category=request.category,
        series_id=request.series_id,
        notes=request.notes,
        priority=request.priority,
    )
    return GlossaryTermResponse(
        id=term_id,
        source=request.source,
        target=request.target,
        source_lang=request.source_lang,
        target_lang=request.target_lang,
        category=request.category,
        series_id=request.series_id,
        notes=request.notes,
        priority=request.priority,
    )


@router.get("/glossary")
async def lookup_glossary(
    source: str,
    source_lang: str = "ja",
    target_lang: str = "en",
    series_id: str = "",
    settings: Settings = Depends(get_settings),
) -> list[dict[str, Any]]:
    """Look up glossary entries for a term."""
    db_path = settings.home / "manga_memory.db"
    store = GlossaryStore(db_path)
    return store.lookup(
        source, source_lang=source_lang, target_lang=target_lang, series_id=series_id
    )


@router.get("/memory/stats")
async def memory_stats(
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Get translation memory statistics."""
    db_path = settings.home / "manga_memory.db"
    tm = TranslationMemory(db_path)
    return tm.get_stats()


@router.post("/memory/store")
async def store_translation(
    source: str = Form(...),
    target: str = Form(...),
    source_lang: str = Form("ja"),
    target_lang: str = Form("en"),
    series_id: str = Form(""),
    chapter_id: str = Form(""),
    text_type: str = Form(""),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Store a translation pair in memory."""
    db_path = settings.home / "manga_memory.db"
    tm = TranslationMemory(db_path)
    entry_id = tm.store(
        source,
        target,
        source_lang=source_lang,
        target_lang=target_lang,
        series_id=series_id,
        chapter_id=chapter_id,
        text_type=text_type,
    )
    return {"id": entry_id, "stored": True}


@router.get("/memory/lookup")
async def lookup_memory(
    source: str,
    source_lang: str = "ja",
    target_lang: str = "en",
    series_id: str = "",
    fuzzy: bool = False,
    settings: Settings = Depends(get_settings),
) -> list[dict[str, Any]]:
    """Look up translations in memory."""
    db_path = settings.home / "manga_memory.db"
    tm = TranslationMemory(db_path)
    if fuzzy:
        return tm.lookup_fuzzy(source, source_lang=source_lang, target_lang=target_lang)
    return tm.lookup_exact(
        source, source_lang=source_lang, target_lang=target_lang, series_id=series_id
    )
