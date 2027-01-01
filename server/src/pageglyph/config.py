"""Configuration loading.

Precedence: explicit CLI flags > environment variables > config.toml > defaults.

Environment variables use ``PAGEGLYPH_`` plus ``__`` for nesting, e.g.
``PAGEGLYPH_TRANSLATE__MODEL=qwen3:4b``.  Secrets are never logged.
"""

from __future__ import annotations

import os
import sys
import tomllib
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, SecretStr, field_validator

APP_NAME = "PageGlyph"


def default_home() -> Path:
    override = os.environ.get("PAGEGLYPH_HOME")
    if override:
        return Path(override).expanduser()
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_NAME
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA", Path.home())) / APP_NAME
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "pageglyph"


class ServerSettings(BaseModel):
    host: str = "127.0.0.1"
    port: int = 51042
    #: Binding to a non-loopback address requires ``public = true``.
    public: bool = False
    #: Optional shared secret. When set, API clients must send
    #: ``Authorization: Bearer <token>`` (loopback ImageTrans clients may use the
    #: form ``password`` field instead).
    api_token: SecretStr | None = None
    cors_origins: list[str] = Field(default_factory=lambda: ["*"])
    #: Extra Host header names allowed to reach administration when the server
    #: is not public.  Loopback names and ``server.host`` are always allowed.
    allowed_hosts: list[str] = Field(default_factory=list)
    max_upload_mb: int = 40
    request_timeout_s: float = 240.0
    tls_cert: str = ""
    tls_key: str = ""
    #: Log request metadata only; never log image bytes or source text.
    access_log: bool = True
    #: Include source/target previews in /api/v1/status and recent history.
    #: Disable before screen sharing or on a shared workstation.
    status_preview: bool = True
    #: Allow /api/v1/fetch-image to read loopback/private addresses.  Off by
    #: default to prevent server-side request forgery; enable only for a
    #: trusted local setup that must translate private-network images.
    allow_private_image_fetch: bool = False

    @field_validator("port")
    @classmethod
    def _valid_port(cls, value: int) -> int:
        if not 1 <= value <= 65535:
            raise ValueError("port must be between 1 and 65535")
        return value


class OcrSettings(BaseModel):
    #: "auto", "vision" (macOS), "rapidocr", "tesseract", "mock".
    provider: str = "auto"
    #: Languages used for OCR and language auto-detection hints.
    languages: list[str] = Field(default_factory=lambda: ["ja", "en"])
    min_score: float = 0.3
    #: Downscale very large screenshots before OCR (pixels, longest side).
    max_side: int = 3000
    #: Merge OCR lines into paragraphs / speech bubbles before translating.
    group_lines: bool = True
    #: Vertical Japanese/Chinese support (rotate tall crops before recognition).
    vertical: bool = True
    #: Re-run OCR on individual Latin lines from very long tiled strips.  This
    #: fixes small-caps confusions (B/E) at the cost of extra OCR calls.
    line_reocr: bool = True
    #: Retry OCR on low-confidence lines that are large enough to be decorative
    #: or SFX text (e.g. sound effects, stylised titles).  Sub-threshold lines
    #: whose bounding box area exceeds ``decorative_min_area`` are upscaled 2×
    #: and re-recognised once; if the second pass scores above ``min_score`` the
    #: improved result replaces the original.  Disabled by default because it
    #: adds latency on pages with many marginal detections.
    decorative_reocr: bool = False
    #: Minimum bounding-box area (px²) for a low-confidence line to qualify as
    #: decorative / SFX text.  Small noise boxes are ignored.
    decorative_min_area: int = 400
    tesseract_cmd: str = "tesseract"
    rapidocr_det_model: str = ""
    rapidocr_rec_model: str = ""
    rapidocr_lang: str = "ch"
    #: Use onnxruntime's CoreML execution provider when RapidOCR is the backend.
    #: Unsupported runtimes fall back to CPU inside RapidOCR.
    use_coreml: bool = False
    #: Operator-managed model revision.  Bump it when swapping weights for a
    #: backend that cannot report its own revision.  Included in the OCR key.
    model_revision: str = ""
    #: Reuse OCR for identical image bytes.
    cache: bool = True


class TranslateSettings(BaseModel):
    #: "auto", "ollama", "mlx", "openai", "none".
    provider: str = "auto"
    base_url: str = ""
    api_key: SecretStr | None = None
    model: str = ""
    #: Operator-managed revision.  Bump it when replacing weights behind the
    #: same model name; it invalidates translation and render cache entries.
    model_revision: str = ""
    #: Local-only by default. Setting an external base URL requires opt-in.
    allow_external: bool = False
    timeout_s: float = 120.0
    batch_size: int = 16
    max_input_chars: int = 12000
    temperature: float = 0.1
    max_tokens: int = 2048
    #: Extra JSON merged into the chat-completions request body.
    extra_body: dict[str, Any] = Field(default_factory=dict)
    #: "batched-json" keeps one request per batch; "single" is one request per segment.
    strategy: Literal["batched-json", "single"] = "batched-json"
    #: Ask OpenAI-compatible servers for JSON mode (not supported by every server).
    json_mode: bool = False
    #: Send stable segment IDs and require structured ID responses.  Measured
    #: ~2x slower on Hy-MT3 (more output tokens), so it is opt-in; the default
    #: positional contract still validates count and non-empty output.
    segment_ids: bool = False
    #: Inject a page-level consistency instruction into each request.
    page_context: bool = True

    #: Optional glossary CSV file with source,target rows.
    glossary_path: str = ""
    #: Reject unknown target languages instead of passing them through.
    source_lang: str = "auto"
    target_lang: str = "en"
    #: Cap on cached translation rows (0 = unlimited).  Oldest entries are
    #: evicted first when the cap is exceeded.
    cache_max_entries: int = 200_000


class ImageSettings(BaseModel):
    #: "inpaint" (OpenCV), "none" (draw over source text).
    text_removal: Literal["inpaint", "none"] = "inpaint"
    inpaint_method: Literal["telea", "ns"] = "telea"
    inpaint_radius: int = 3
    mask_dilation: int = 3
    #: Extra mask dilation proportional to glyph height (0 disables).
    #: A fixed radius either leaves halos on big text or eats line art on small
    #: text; scaling the radius to the local text size keeps both clean.
    mask_dilation_ratio: float = 0.12
    #: Opaque bubble fill instead of per-pixel inpainting.
    background: Literal["auto", "white", "black", "none"] = "auto"
    font_path: str = ""
    min_font_size: int = 9
    max_font_size: int = 96
    #: Line spacing multiplier.
    line_spacing: float = 1.08
    output_format: Literal["jpeg", "png", "webp"] = "jpeg"
    quality: int = 90
    #: Keep a translucent plate behind translated text for readability.
    text_plate: bool = False
    plate_opacity: int = 190


class CacheSettings(BaseModel):
    enabled: bool = True
    path: str = ""
    #: 0 keeps entries forever; otherwise prune after N days.
    ttl_days: int = 0
    #: Cache translated text and OCR; rendered images are cached separately.
    store_images: bool = True
    #: Per-table entry caps; 0 means unlimited.  Oldest entries are evicted.
    max_ocr_entries: int = 20_000
    max_image_entries: int = 2_000
    max_page_stats_entries: int = 50_000


class PdfSettings(BaseModel):
    dpi: int = 180
    max_pages: int = 100
    #: Longest output side per rendered page.
    max_side: int = 3000
    #: Reject a page whose rendered pixel count would exceed this before
    #: allocating the bitmap (decompression-bomb guard).
    max_pixels: int = 40_000_000
    #: Background job admission and retention.
    job_max_active: int = Field(default=2, ge=1)
    job_max_queued: int = Field(default=6, ge=0)
    job_max_jobs: int = Field(default=20, ge=1)
    job_ttl_days: float = Field(default=7.0, ge=0)
    job_queue_timeout_s: float = Field(default=300.0, gt=0)


class WebSettings(BaseModel):
    #: Serve the browser-like web UI at /web.
    enabled: bool = True
    #: Allow the proxy to reach loopback/private hosts (local test pages).
    allow_private_fetch: bool = False
    max_html_mb: int = 8
    timeout_s: float = 30.0
    max_redirects: int = 5


class ObservabilitySettings(BaseModel):
    log_level: str = "INFO"
    #: Prometheus text at /metrics; no external telemetry is ever sent.
    metrics: bool = True


class JobsSettings(BaseModel):
    """Bounded stage execution for OCR, translation and rendering."""

    enabled: bool = True
    #: Requests allowed to wait for a busy stage before a 429 is returned.
    max_waiters: int = Field(default=8, ge=1)
    #: Maximum time a request may wait for a stage before a 503.
    queue_timeout_s: float = Field(default=30.0, gt=0)
    ocr_concurrency: int = Field(default=1, ge=1)
    translate_concurrency: int = Field(default=1, ge=1)
    render_concurrency: int = Field(default=2, ge=1)


class Settings(BaseModel):
    home: Path = Field(default_factory=default_home)
    server: ServerSettings = Field(default_factory=ServerSettings)
    ocr: OcrSettings = Field(default_factory=OcrSettings)
    translate: TranslateSettings = Field(default_factory=TranslateSettings)
    image: ImageSettings = Field(default_factory=ImageSettings)
    cache: CacheSettings = Field(default_factory=CacheSettings)
    pdf: PdfSettings = Field(default_factory=PdfSettings)
    web: WebSettings = Field(default_factory=WebSettings)
    jobs: JobsSettings = Field(default_factory=JobsSettings)
    observability: ObservabilitySettings = Field(default_factory=ObservabilitySettings)

    def ensure_dirs(self) -> None:
        self.home.mkdir(parents=True, exist_ok=True)
        (self.home / "models").mkdir(exist_ok=True)
        (self.home / "cache").mkdir(exist_ok=True)
        (self.home / "logs").mkdir(exist_ok=True)
        (self.home / "jobs").mkdir(exist_ok=True)

    def cache_path(self) -> Path:
        if self.cache.path:
            return Path(self.cache.path).expanduser()
        return self.home / "cache" / "pageglyph.sqlite3"


def _apply_env(data: dict[str, Any], prefix: str = "PAGEGLYPH_") -> None:
    for key, raw in os.environ.items():
        if not key.startswith(prefix) or key in {"PAGEGLYPH_HOME"}:
            continue
        path = key[len(prefix) :].lower().split("__")
        if not path:
            continue
        cursor = data
        for part in path[:-1]:
            child = cursor.get(part)
            if not isinstance(child, dict):
                child = {}
                cursor[part] = child
            cursor = child
        cursor[path[-1]] = _parse_env_value(raw)


def _parse_env_value(raw: str) -> Any:
    lowered = raw.strip().lower()
    if lowered in {"true", "false"}:
        return lowered == "true"
    if lowered in {"null", "nil"}:
        return None
    if raw.isdigit():
        return int(raw)
    if raw.count(",") and all(part.strip() for part in raw.split(",")):
        return [part.strip() for part in raw.split(",")]
    try:
        return float(raw)
    except ValueError:
        return raw


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    result = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def load_settings(
    config_file: str | Path | None = None, *, overrides: dict[str, Any] | None = None
) -> Settings:
    home = default_home()
    candidates: list[Path] = []
    if config_file:
        candidates.append(Path(config_file).expanduser())
    else:
        candidates.extend([home / "config.toml", Path.cwd() / "pageglyph.toml"])
    data: dict[str, Any] = {}
    for path in candidates:
        if path.is_file():
            with path.open("rb") as fh:
                data = _deep_merge(data, tomllib.load(fh))
    data["home"] = str(home)
    _apply_env(data)
    if overrides:
        data = _deep_merge(data, overrides)
    settings = Settings.model_validate(data)
    settings.ensure_dirs()
    return settings
