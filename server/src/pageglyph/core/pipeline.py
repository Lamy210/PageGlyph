"""End-to-end OCR -> translate -> erase -> typeset pipeline."""

from __future__ import annotations

import contextlib
import csv
import json
import logging
import sqlite3
import threading
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from pageglyph import __version__
from pageglyph.config import Settings
from pageglyph.core.cache import Cache, digest
from pageglyph.core.grouping import group_lines
from pageglyph.core.jobs import JobScheduler
from pageglyph.core.lang import detect, normalize, ocr_languages_for
from pageglyph.core.prompts import PAGE_CONTEXT_NOTE
from pageglyph.core.types import (
    OcrResult,
    PageResult,
    Rect,
    TextGroup,
    TextLine,
    TranslationRequest,
)
from pageglyph.image.inpaint import remove_text
from pageglyph.image.io import DecodedImage, decode_image, encode_image
from pageglyph.image.render import draw_groups
from pageglyph.ocr import build_ocr
from pageglyph.ocr.base import OCR_PREPROCESS_VERSION, OcrEngine
from pageglyph.translate import build_translator, translator_from_imagetrans_apis
from pageglyph.translate.base import TranslationCancelled, Translator

log = logging.getLogger(__name__)

ProgressCallback = Callable[[str, int, int], None]
DetailsCallback = Callable[[dict[str, Any]], None]


class Pipeline:
    def __init__(
        self,
        settings: Settings,
        *,
        ocr: OcrEngine | None = None,
        translator: Translator | None = None,
        cache: Cache | None = None,
        scheduler: JobScheduler | None = None,
    ) -> None:
        self.settings = settings
        self.scheduler = scheduler or JobScheduler(settings.jobs)
        self.cache = (
            cache
            if cache is not None
            else Cache(
                settings.cache_path(),
                enabled=settings.cache.enabled,
                ttl_days=settings.cache.ttl_days,
                max_entries=settings.translate.cache_max_entries,
                max_ocr_entries=settings.cache.max_ocr_entries,
                max_image_entries=settings.cache.max_image_entries,
                max_page_stats_entries=settings.cache.max_page_stats_entries,
            )
        )
        self._ocr = ocr
        self._translator = translator
        self._lock = threading.Lock()
        self._glossary = _load_glossary(settings.translate.glossary_path)
        self._glossary_variant = digest(
            "glossary", json.dumps(self._glossary, sort_keys=True, ensure_ascii=False)
        )
        self._last_error: str = ""

    # -- resources -----------------------------------------------------
    @property
    def ocr(self) -> OcrEngine:
        if self._ocr is None:
            with self._lock:
                if self._ocr is None:
                    self._ocr = build_ocr(self.settings.ocr)
                    # Line re-OCR is valuable for the fast Latin Vision path but
                    # makes RapidOCR on a 59-line strip ~2.5x slower.  Keep it
                    # for Vision/hybrid; RapidOCR relies on native-resolution tiles.
                    self._ocr.line_reocr = (
                        self.settings.ocr.line_reocr
                        and getattr(self._ocr, "name", "") != "rapidocr"
                    )
        return self._ocr

    @property
    def translator(self) -> Translator:
        if self._translator is None:
            with self._lock:
                if self._translator is None:
                    self._translator = build_translator(self.settings.translate)
        return self._translator

    def set_translator(self, translator: Translator | None) -> None:
        self._translator = translator

    def set_metrics(self, metrics: object) -> None:
        """Attach a Metrics instance to the translator (if it supports it)."""
        translator = self.translator
        if hasattr(translator, "_metrics"):
            translator._metrics = metrics  # type: ignore[attr-defined]

    @property
    def last_error(self) -> str:
        return self._last_error

    def engine_info(self) -> dict[str, str]:
        """Report engines without initialising a model just to answer status."""
        ocr = getattr(self._ocr, "name", None) or self.settings.ocr.provider or "auto"
        translator = self._translator
        if translator is not None:
            translation = translator.name
            model = translator.model
        else:
            translation = self.settings.translate.provider or "auto"
            model = self.settings.translate.model
        return {"ocr": str(ocr), "translation": str(translation), "model": str(model)}

    # -- OCR -----------------------------------------------------------
    def ocr_image(
        self,
        decoded: DecodedImage,
        *,
        source_lang: str = "auto",
        cache: bool | None = None,
        cancel_event: threading.Event | None = None,
        job_id: str = "",
    ) -> OcrResult:
        languages = ocr_languages_for(source_lang, self.settings.ocr.languages)
        use_cache = self.settings.ocr.cache if cache is None else cache
        key: str | None = None
        if use_cache and self.cache.enabled:
            key = digest(
                "ocr3",
                decoded.content_digest,
                self.ocr.name,
                self.ocr.cache_identity,
                self.settings.ocr.model_revision,
                OCR_PREPROCESS_VERSION,
                ",".join(languages),
                self.settings.ocr.max_side,
                self.settings.ocr.min_score,
                self.settings.ocr.rapidocr_lang,
                self.settings.ocr.line_reocr,
                self.settings.ocr.vertical,
                self.settings.ocr.decorative_reocr,
                self.settings.ocr.decorative_min_area,
            )
            cached = self.cache.get_ocr(key)
            if cached is not None:
                return cached
        with self.scheduler.stage("ocr", cancel_event=cancel_event, job_id=job_id or ""):
            result = self.ocr.recognize(
                decoded.image, languages, max_side=self.settings.ocr.max_side
            )
        if key is not None:
            self.cache.put_ocr(key, result)
        return result

    # -- translation ---------------------------------------------------
    def translate_texts(
        self,
        texts: list[str],
        *,
        source_lang: str = "auto",
        target_lang: str = "",
        translator: Translator | None = None,
        context: str = "",
        use_cache: bool = True,
        cancel_event: threading.Event | None = None,
        glossary: dict[str, str] | None = None,
        series_id: str = "",
    ) -> tuple[list[str], Translator, bool]:
        translator = translator or self.translator
        source = normalize(source_lang) if source_lang else "auto"
        target = normalize(target_lang or self.settings.translate.target_lang)
        if not texts:
            return [], translator, False
        effective_glossary = dict(glossary if glossary is not None else self._glossary)
        if series_id:
            effective_glossary = _merge_character_names(
                effective_glossary, series_id, self.settings
            )
        variant = self._cache_variant(context, effective_glossary, translator)
        if source == "auto":
            guessed = detect(" ".join(texts))
            if guessed not in {"auto", "unknown"}:
                source = guessed
        cached: dict[str, str] = {}
        if use_cache and self.cache.enabled:
            cached = self.cache.get_translations(
                translator.name,
                translator.model or "",
                source,
                target,
                texts,
                variant=variant,
            )
        missing: list[str] = []
        seen: set[str] = set()
        for text in texts:
            if text not in cached and text not in seen:
                seen.add(text)
                missing.append(text)
        if missing:
            segment_ids = (
                [f"s{index}" for index in range(len(missing))]
                if self.settings.translate.segment_ids
                and getattr(translator, "supports_segment_ids", False)
                else None
            )
            with self.scheduler.stage(
                "translate", cancel_event=cancel_event, job_id=series_id or ""
            ):
                result = translator.translate(
                    TranslationRequest(
                        texts=missing,
                        source_lang=source,
                        target_lang=target,
                        context=context,
                        glossary=effective_glossary,
                        segment_ids=segment_ids,
                    )
                )
            produced = dict(zip(missing, result.texts, strict=True))
            if use_cache and self.cache.enabled:
                self.cache.put_translations(
                    translator.name,
                    translator.model or "",
                    source,
                    target,
                    produced,
                    variant=variant,
                )
            cached.update(produced)
        return [cached.get(text, text) for text in texts], translator, bool(missing)

    def translate_image(
        self,
        data: str | bytes | DecodedImage,
        *,
        source_lang: str = "auto",
        target_lang: str = "",
        without_image: bool = False,
        translator: Translator | None = None,
        template: str = "",
        context: str = "",
        output_format: str | None = None,
        progress: ProgressCallback | None = None,
        on_details: DetailsCallback | None = None,
        no_cache: bool = False,
        cancel_event: threading.Event | None = None,
        series_id: str = "",
    ) -> PageResult:
        job_id = series_id or uuid.uuid4().hex[:8]

        def check_cancel() -> None:
            if cancel_event is not None and cancel_event.is_set():
                raise TranslationCancelled("translation cancelled")

        def report(stage: str, done: int = 0, total: int = 1) -> None:
            if progress is not None:
                progress(stage, done, total)

        started = time.perf_counter()
        check_cancel()
        decoded = data if isinstance(data, DecodedImage) else decode_image(data)
        target = normalize(target_lang or self.settings.translate.target_lang)
        source = normalize(source_lang)
        if on_details:
            on_details(
                {
                    "width": decoded.width,
                    "height": decoded.height,
                    "sourceLang": source,
                    "targetLang": target,
                    "page": 1,
                    "pages": 1,
                }
            )
        context_note = self._context_note(template, context)
        active_translator = translator
        try:
            active_translator = translator or self.translator
        except Exception:
            active_translator = None
        fmt = output_format or self.settings.image.output_format
        render_key: str | None = None
        report("cache")
        if self.cache.enabled and self.settings.cache.store_images and not no_cache:
            render_key = digest(
                "render2",
                __version__,
                decoded.content_digest,
                source,
                target,
                active_translator.name if active_translator else "",
                active_translator.model if active_translator else "",
                template,
                digest("context", context_note),
                self._glossary_variant,
                self._translation_variant(active_translator),
                fmt,
                json.dumps(self.settings.image.model_dump(), sort_keys=True),
                json.dumps(self.settings.ocr.model_dump(), sort_keys=True),
            )
            cached = self.cache.get_image(render_key)
            if cached is not None and cached[2]:
                image_bytes, media_type, meta_raw = cached
                try:
                    meta = json.loads(meta_raw)
                except json.JSONDecodeError:
                    meta = {}
                if isinstance(meta, dict) and meta.get("imgMap"):
                    restored_groups = _restore_groups(meta.get("groups") or [])
                    report("cached")
                    return PageResult(
                        image=b"" if without_image else image_bytes,
                        media_type="" if without_image else media_type,
                        lines=[line for group in restored_groups for line in group.lines],
                        groups=restored_groups,
                        source_lang=meta.get("sourceLang", source),
                        target_lang=target,
                        engine=meta.get("engine", ""),
                        model=meta.get("model", ""),
                        elapsed_ms=0.0,
                        cached=True,
                        width=decoded.width,
                        height=decoded.height,
                        timings=meta.get("timings", {}),
                        cached_map=meta.get("imgMap"),
                    )
                # Corrupt/partial metadata: fall through and recompute.

        check_cancel()
        report("ocr")
        ocr_started = time.perf_counter()
        ocr_result = self.ocr_image(
            decoded,
            source_lang=source,
            cache=not no_cache,
            cancel_event=cancel_event,
            job_id=job_id,
        )
        ocr_ms = (time.perf_counter() - ocr_started) * 1000
        check_cancel()
        if source == "auto":
            joined = " ".join(line.text for line in ocr_result.lines)
            guessed = detect(joined)
            if guessed not in {"auto", "unknown"}:
                source = guessed

        report("group")
        groups: list[TextGroup] = []
        if ocr_result.lines:
            if self.settings.ocr.group_lines:
                panel_rects = None
                vertical_majority = sum(
                    line.direction == "vertical" for line in ocr_result.lines
                ) * 2 > len(ocr_result.lines)
                if template in {"manga", "webtoon"} or vertical_majority:
                    from pageglyph.image.panels import detect_panels

                    detected = detect_panels(decoded.image)
                    if len(detected) >= 2:
                        panel_rects = detected
                groups, _stats = group_lines(ocr_result.lines, panels=panel_rects)
            else:
                groups = [
                    TextGroup.from_lines([line], group_id=i)
                    for i, line in enumerate(ocr_result.lines)
                ]
        if on_details:
            on_details(
                {
                    "ocrLines": len(ocr_result.lines),
                    "groups": len(groups),
                    "preview": [group.text[:180] for group in groups[:12]],
                }
            )

        engine_name = translator.name if translator else ""
        model_name = translator.model if translator else ""
        translate_ms = 0.0
        if groups:
            if translator is None:
                translator = self.translator
            engine_name, model_name = translator.name, translator.model
            report("translate", 0, len(groups))
            translate_started = time.perf_counter()

            # Build per-panel text lookup for neighbor context injection.
            panel_texts: dict[int | None, list[str]] = {}
            for g in groups:
                panel_texts.setdefault(g.panel_id, []).append(g.text)
            sorted_panel_ids = sorted(
                panel_texts.keys(), key=lambda pid: (pid is None, pid if pid is not None else 0)
            )

            def _panel_context(panel_id: int | None) -> str:
                """Return context_note augmented with prev/next panel source text."""
                parts: list[str] = []
                if context_note:
                    parts.append(context_note)
                if panel_id is not None and len(sorted_panel_ids) > 1:
                    idx = sorted_panel_ids.index(panel_id)
                    if idx > 0:
                        prev_pid = sorted_panel_ids[idx - 1]
                        if prev_pid is not None:
                            prev_text = " ".join(panel_texts[prev_pid])[:300]
                            if prev_text:
                                parts.append(f"[Previous panel text]: {prev_text}")
                    if idx < len(sorted_panel_ids) - 1:
                        next_pid = sorted_panel_ids[idx + 1]
                        if next_pid is not None:
                            next_text = " ".join(panel_texts[next_pid])[:300]
                            if next_text:
                                parts.append(f"[Next panel text]: {next_text}")
                return "\n".join(parts) if parts else ""

            # Translate groups panel-by-panel so each gets neighbor context.
            translated_all: list[str] = []
            groups_ordered: list[TextGroup] = []
            for pid in sorted_panel_ids:
                p_groups = [g for g in groups if g.panel_id == pid]
                p_texts = [g.text for g in p_groups]
                p_context = _panel_context(pid)
                p_translated, translator, _ = self.translate_texts(
                    p_texts,
                    source_lang=source,
                    target_lang=target,
                    translator=translator,
                    context=p_context,
                    use_cache=not no_cache,
                    cancel_event=cancel_event,
                    series_id=series_id,
                )
                translated_all.extend(p_translated)
                groups_ordered.extend(p_groups)

            translate_ms = (time.perf_counter() - translate_started) * 1000
            check_cancel()
            report("translate", len(groups), len(groups))
            for group, text in zip(groups_ordered, translated_all, strict=True):
                group.target = text
            if on_details:
                on_details(
                    {
                        "targets": [group.target[:180] for group in groups[:12] if group.target],
                        "translated": len(groups),
                    }
                )
            engine_name, model_name = translator.name, translator.model or ""

        image_bytes = b""
        media_type = ""
        render_ms = 0.0
        check_cancel()
        if not without_image:
            report("render")
            render_started = time.perf_counter()
            with self.scheduler.stage("render", cancel_event=cancel_event, job_id=job_id):
                rendered = self._render(decoded.image, groups, target)
            image_bytes, media_type = encode_image(
                rendered, fmt=fmt, quality=self.settings.image.quality
            )
            render_ms = (time.perf_counter() - render_started) * 1000

        check_cancel()
        report("done")
        elapsed = (time.perf_counter() - started) * 1000
        result = PageResult(
            image=image_bytes,
            media_type=media_type,
            lines=ocr_result.lines,
            groups=groups,
            source_lang=source,
            target_lang=target,
            engine=engine_name,
            model=model_name,
            elapsed_ms=round(elapsed, 1),
            width=decoded.width,
            height=decoded.height,
            timings={
                "ocr_ms": round(ocr_ms, 1),
                "translate_ms": round(translate_ms, 1),
                "render_ms": round(render_ms, 1),
            },
        )
        if image_bytes and render_key is not None:
            self.cache.put_image(
                render_key,
                image_bytes,
                media_type,
                json.dumps(
                    {
                        "imgMap": result.img_map(),
                        "groups": [group.to_dict() for group in result.groups],
                        "engine": engine_name,
                        "model": model_name,
                        "sourceLang": source,
                        "targetLang": target,
                        "timings": result.timings,
                    },
                    ensure_ascii=False,
                ),
            )
        return result

    def translate_region(
        self,
        data: str | bytes | DecodedImage,
        *,
        source_lang: str = "auto",
        target_lang: str = "",
        translator: Translator | None = None,
        progress: ProgressCallback | None = None,
        on_details: DetailsCallback | None = None,
        cancel_event: threading.Event | None = None,
        series_id: str = "",
    ) -> dict[str, Any]:
        job_id = series_id or uuid.uuid4().hex[:8]
        if progress:
            progress("ocr", 0, 1)
        decoded = data if isinstance(data, DecodedImage) else decode_image(data)
        if on_details:
            on_details(
                {
                    "width": decoded.width,
                    "height": decoded.height,
                    "sourceLang": normalize(source_lang),
                    "targetLang": normalize(target_lang or self.settings.translate.target_lang),
                    "page": 1,
                    "pages": 1,
                }
            )
        ocr_result = self.ocr_image(
            decoded,
            source_lang=source_lang,
            cache=False,
            cancel_event=cancel_event,
            job_id=job_id,
        )
        source_text = " ".join(line.text for line in ocr_result.lines if line.text).strip()
        target = normalize(target_lang or self.settings.translate.target_lang)
        if on_details:
            on_details(
                {
                    "ocrLines": len(ocr_result.lines),
                    "preview": [source_text[:180]] if source_text else [],
                }
            )
        targets: list[dict[str, str]] = []
        if source_text:
            if progress:
                progress("translate", 0, 1)
            translations, translator, _ = self.translate_texts(
                [source_text],
                source_lang=source_lang,
                target_lang=target,
                translator=translator,
                use_cache=True,
                cancel_event=cancel_event,
                series_id=job_id,
            )
            targets.append({"engine": translator.name, "text": translations[0]})
            if on_details:
                on_details({"targets": [translations[0][:180]]})
        return {
            "source": source_text,
            "target": targets,
            "boxes": [line.to_imagetrans(include_target=False) for line in ocr_result.lines],
            "sourceLang": normalize(source_lang),
            "targetLang": target,
        }

    def _translation_variant(self, translator: Translator | None = None) -> str:
        settings = self.settings.translate
        identity = translator.cache_identity if translator is not None else ""
        return digest(
            "translate",
            __version__,
            settings.model_revision,
            settings.temperature,
            settings.max_tokens,
            settings.batch_size,
            settings.strategy,
            settings.json_mode,
            settings.page_context,
            identity,
        )

    def _cache_variant(
        self,
        context: str,
        glossary: dict[str, str] | None = None,
        translator: Translator | None = None,
    ) -> str:
        glossary_variant = digest(
            "glossary",
            json.dumps(
                glossary if glossary is not None else self._glossary,
                sort_keys=True,
                ensure_ascii=False,
            ),
        )
        return (
            glossary_variant
            + ":"
            + digest("context", context, self._translation_variant(translator))[:16]
        )

    def _context_note(self, template: str, explicit: str) -> str:
        notes: list[str] = []
        if explicit:
            notes.append(explicit)
        if self.settings.translate.page_context:
            if template == "manga":
                notes.append("This is a manga page. " + PAGE_CONTEXT_NOTE)
            elif template == "webtoon":
                notes.append("This is a webtoon page. " + PAGE_CONTEXT_NOTE)
            elif template in {"cg", "comics", "chinese-manhua"}:
                notes.append(PAGE_CONTEXT_NOTE)
            else:
                notes.append(PAGE_CONTEXT_NOTE)
        return "\n".join(notes)

    def _render(self, image: Image.Image, groups: list[TextGroup], target_lang: str) -> Image.Image:
        working = image.convert("RGBA") if image.mode == "RGBA" else image.convert("RGB")
        array = np.asarray(working.convert("RGB"))
        cleaned = remove_text(array, groups, self.settings.image)
        rendered = Image.fromarray(cleaned)
        if working.mode == "RGBA":
            rendered = rendered.convert("RGBA")
        draw_groups(rendered, groups, self.settings.image, target_lang=target_lang)
        return rendered

    def retranslate_region(
        self,
        image: Image.Image,
        groups: list[TextGroup],
        *,
        region: Rect | list[int] | None = None,
        source_lang: str = "auto",
        target_lang: str = "",
        translator: Translator | None = None,
        cancel_event: threading.Event | None = None,
    ) -> tuple[Image.Image, list[TextGroup]]:
        """Re-translate and re-render a subset of groups on an already-translated page.

        Parameters
        ----------
        image:
            The currently rendered (translated) page image.
        groups:
            Full list of ``TextGroup`` objects from the prior translation.
        region:
            Either a ``Rect`` bounding box (selects groups whose centroid falls
            inside) or a list of group indices to re-translate.  When *None*,
            all groups are re-translated.
        source_lang, target_lang:
            Language hints forwarded to the translator.
        translator:
            Optional per-request translator override.
        cancel_event:
            Cooperative cancellation signal.

        Returns
        -------
        tuple[Image.Image, list[TextGroup]]
            The updated page image and the full groups list with target text
            refreshed for the selected region.
        """
        target = normalize(target_lang or self.settings.translate.target_lang)

        # --- select groups --------------------------------------------------
        if region is None:
            selected_indices = set(range(len(groups)))
        elif isinstance(region, list):
            selected_indices = {i for i in region if 0 <= i < len(groups)}
        else:  # Rect
            selected_indices = set()
            for idx, g in enumerate(groups):
                cx = g.rect.x + g.rect.width / 2
                cy = g.rect.y + g.rect.height / 2
                if (
                    region.x <= cx <= region.x + region.width
                    and region.y <= cy <= region.y + region.height
                ):
                    selected_indices.add(idx)

        if not selected_indices:
            return image.copy(), list(groups)

        selected = [groups[i] for i in sorted(selected_indices)]

        # --- translate ------------------------------------------------------
        texts = [g.text for g in selected]
        translations, _, _ = self.translate_texts(
            texts,
            source_lang=source_lang,
            target_lang=target,
            translator=translator,
            use_cache=True,
            cancel_event=cancel_event,
        )

        # Update target text on selected groups (mutate copies)
        updated_groups = list(groups)
        for new_target, idx in zip(translations, sorted(selected_indices), strict=True):
            g = updated_groups[idx]
            updated_groups[idx] = TextGroup(
                lines=g.lines,
                text=g.text,
                rect=g.rect,
                direction=g.direction,
                target=new_target,
                id=g.id,
                panel_id=getattr(g, "panel_id", None),
            )

        # --- inpaint + typeset only the selected region ---------------------
        working = image.convert("RGBA") if image.mode == "RGBA" else image.convert("RGB")
        array = np.asarray(working.convert("RGB"))
        cleaned = remove_text(array, selected, self.settings.image)
        rendered = Image.fromarray(cleaned)
        if working.mode == "RGBA":
            rendered = rendered.convert("RGBA")
        draw_groups(
            rendered,
            [updated_groups[i] for i in sorted(selected_indices)],
            self.settings.image,
            target_lang=target,
        )

        return rendered, updated_groups

    # -- ImageTrans per-request config ---------------------------------
    def translator_for_request(self, apis: str | None) -> Translator | None:
        return translator_from_imagetrans_apis(
            apis,
            self.settings.translate,
            allow_private=not self.settings.server.public,
        )

    def close(self) -> None:
        translator = self._translator
        if translator is not None:
            close = getattr(translator, "close", None)
            if callable(close):
                try:
                    close()
                except Exception:
                    log.debug("translator close failed", exc_info=True)
        self.cache.close()


def _restore_groups(payload: object) -> list[TextGroup]:
    """Rebuild groups serialized by ``TextGroup.to_dict`` (best effort)."""
    if not isinstance(payload, list):
        return []
    groups: list[TextGroup] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        lines: list[TextLine] = []
        for raw in item.get("lines") or []:
            if not isinstance(raw, dict):
                continue
            geo = raw.get("geometry") or {}
            try:
                rect = Rect(
                    int(geo.get("X", 0)),
                    int(geo.get("Y", 0)),
                    max(1, int(geo.get("width", 1))),
                    max(1, int(geo.get("height", 1))),
                )
            except (TypeError, ValueError):
                continue
            line = TextLine(
                text=str(raw.get("text") or ""),
                rect=rect,
                target=str(raw.get("target") or ""),
            )
            target_geo = raw.get("targetGeometry")
            if isinstance(target_geo, dict):
                with contextlib.suppress(TypeError, ValueError):
                    line.target_rect = Rect(
                        int(target_geo.get("X", rect.x)),
                        int(target_geo.get("Y", rect.y)),
                        max(1, int(target_geo.get("width", rect.width))),
                        max(1, int(target_geo.get("height", rect.height))),
                    )
            lines.append(line)
        geo = item.get("geometry") or {}
        try:
            rect = Rect(
                int(geo.get("X", 0)),
                int(geo.get("Y", 0)),
                max(1, int(geo.get("width", 1))),
                max(1, int(geo.get("height", 1))),
            )
        except (TypeError, ValueError):
            continue
        panel_id_raw = item.get("panelId")
        panel_id: int | None = None
        if isinstance(panel_id_raw, int):
            panel_id = panel_id_raw
        groups.append(
            TextGroup(
                lines=lines,
                text=str(item.get("text") or ""),
                rect=rect,
                direction="vertical" if item.get("direction") == "vertical" else "horizontal",
                target=str(item.get("target") or ""),
                id=int(item.get("id") or len(groups))
                if isinstance(item.get("id"), int)
                else len(groups),
                panel_id=panel_id,
            )
        )
    return groups


def _merge_character_names(
    glossary: dict[str, str], series_id: str, settings: Settings
) -> dict[str, str]:
    """Merge character name mappings from SQLite into the effective glossary.

    Character names take priority over static glossary entries so that
    per-series name translations remain consistent across pages/chapters.
    Returns a *new* dict; the input is not mutated.
    """
    if not series_id:
        return glossary
    try:
        from pageglyph.manga.memory import GlossaryStore

        db_path = settings.home / "manga_memory.db"
        store = GlossaryStore(db_path)
        char_names = store.get_character_names(series_id)
        if not char_names:
            return glossary
        merged = dict(glossary)
        merged.update(char_names)
        return merged
    except sqlite3.Error as exc:
        log.warning("failed to load character names for series %s: %s", series_id, exc)
        return glossary


def _load_glossary(path: str) -> dict[str, str]:
    if not path:
        return {}
    file = Path(path).expanduser()
    if not file.is_file():
        log.warning("glossary file not found: %s", file)
        return {}
    glossary: dict[str, str] = {}
    try:
        with file.open(encoding="utf-8-sig", newline="") as handle:
            sample = handle.read(2048)
            handle.seek(0)
            dialect = csv.Sniffer().sniff(sample, delimiters=",\t") if sample else csv.excel
            reader = csv.reader(handle, dialect)
            for row in reader:
                if len(row) >= 2 and row[0].strip() and not row[0].startswith("#"):
                    glossary[row[0].strip()] = row[1].strip()
    except Exception as exc:
        log.warning("failed to load glossary: %s", exc)
    return glossary


def result_to_imagetrans(result: PageResult, *, include_image: bool = True) -> dict[str, Any]:
    payload: dict[str, Any] = {"success": True, "imgMap": result.img_map()}
    if include_image and result.image:
        import base64

        payload["img"] = base64.b64encode(result.image).decode("ascii")
    return payload


def result_debug_json(result: PageResult) -> str:
    return json.dumps(result.img_map(), ensure_ascii=False)
