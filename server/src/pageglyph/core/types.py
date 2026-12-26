"""Shared domain types for the translation pipeline."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

LanguageCode = str
Direction = Literal["horizontal", "vertical"]


@dataclass(frozen=True)
class Rect:
    """Axis-aligned rectangle in image pixel coordinates."""

    x: int
    y: int
    width: int
    height: int

    @property
    def right(self) -> int:
        return self.x + self.width

    @property
    def bottom(self) -> int:
        return self.y + self.height

    @property
    def area(self) -> int:
        return max(0, self.width) * max(0, self.height)

    def union(self, other: Rect) -> Rect:
        x1 = min(self.x, other.x)
        y1 = min(self.y, other.y)
        x2 = max(self.right, other.right)
        y2 = max(self.bottom, other.bottom)
        return Rect(x1, y1, x2 - x1, y2 - y1)

    def expand(self, amount: int) -> Rect:
        return Rect(
            self.x - amount, self.y - amount, self.width + amount * 2, self.height + amount * 2
        )

    def to_dict(self) -> dict[str, int]:
        return {"X": self.x, "Y": self.y, "width": self.width, "height": self.height}

    @classmethod
    def from_polygon(cls, points: list[tuple[float, float]]) -> Rect:
        xs = [p[0] for p in points]
        ys = [p[1] for p in points]
        x1, y1 = int(min(xs)), int(min(ys))
        x2, y2 = int(max(xs)), int(max(ys))
        return cls(x1, y1, max(1, x2 - x1), max(1, y2 - y1))


@dataclass
class TextLine:
    """One OCR text line and its optional translation."""

    text: str
    rect: Rect
    polygon: list[tuple[float, float]] = field(default_factory=list)
    score: float = 1.0
    direction: Direction = "horizontal"
    target: str = ""
    target_rect: Rect | None = None
    group_id: int | None = None

    def to_imagetrans(self, *, include_target: bool = True) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "text": self.text,
            "target": self.target if include_target else "",
            "geometry": self.rect.to_dict(),
        }
        if self.target_rect is not None:
            payload["targetGeometry"] = self.target_rect.to_dict()
        if self.direction == "vertical":
            payload["direction"] = "vertical"
        return payload


@dataclass
class TextGroup:
    """A paragraph or speech-bubble: several lines translated together."""

    lines: list[TextLine]
    text: str
    rect: Rect
    direction: Direction = "horizontal"
    target: str = ""
    id: int = 0
    #: Index of the panel this group belongs to (reading order), or None.
    panel_id: int | None = None

    @classmethod
    def from_lines(cls, lines: list[TextLine], *, group_id: int = 0) -> TextGroup:
        rect = lines[0].rect
        for line in lines[1:]:
            rect = rect.union(line.rect)
        direction: Direction = (
            "vertical"
            if sum(line.direction == "vertical" for line in lines) * 2 > len(lines)
            else "horizontal"
        )
        return cls(
            lines=list(lines),
            text=join_lines([line.text for line in lines], direction),
            rect=rect,
            direction=direction,
            id=group_id,
        )

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "id": self.id,
            "text": self.text,
            "target": self.target,
            "geometry": self.rect.to_dict(),
            "direction": self.direction,
            "lines": [line.to_imagetrans() for line in self.lines],
        }
        if self.panel_id is not None:
            result["panelId"] = self.panel_id
        return result


def join_lines(texts: list[str], direction: Direction = "horizontal") -> str:
    """Join OCR lines into readable prose without inventing punctuation."""
    cleaned = [t.strip() for t in texts if t and t.strip()]
    if not cleaned:
        return ""
    if direction == "vertical":
        # Vertical CJK columns read top-to-bottom; no separator is natural.
        return "".join(cleaned)
    out = cleaned[0]
    for text in cleaned[1:]:
        if _is_cjk_edge(out[-1]) and _is_cjk_edge(text[0]):
            out += text
        elif out.endswith("-"):
            out = out[:-1] + text
        else:
            out += " " + text
    return out


def _is_cjk_edge(ch: str) -> bool:
    code = ord(ch)
    return (
        0x3040 <= code <= 0x30FF  # kana
        or 0x3400 <= code <= 0x4DBF  # CJK ext A
        or 0x4E00 <= code <= 0x9FFF  # CJK
        or 0xF900 <= code <= 0xFAFF
        or 0xFF00 <= code <= 0xFFEF
    )


@dataclass
class TranslationRequest:
    texts: list[str]
    source_lang: str = "auto"
    target_lang: str = "en"
    context: str = ""
    glossary: dict[str, str] = field(default_factory=dict)
    #: Optional stable IDs aligned with ``texts``.  When set, structured
    #: providers must return the same IDs in the same order.
    segment_ids: list[str] | None = None


@dataclass
class TranslationResult:
    texts: list[str]
    engine: str
    cached: bool = False
    model: str = ""
    usage: dict[str, int] = field(default_factory=dict)


@dataclass
class OcrResult:
    lines: list[TextLine]
    engine: str
    elapsed_ms: float = 0.0
    #: Sub-threshold decorative text candidates stashed by OCR engines
    #: when ``decorative_reocr`` is enabled.
    decorative_candidates: list[tuple[Rect, float]] = field(default_factory=list)


@dataclass
class PageResult:
    """Result of translating one raster page."""

    image: bytes
    media_type: str
    lines: list[TextLine]
    groups: list[TextGroup]
    source_lang: str
    target_lang: str
    engine: str
    model: str
    elapsed_ms: float = 0.0
    cached: bool = False
    width: int = 0
    height: int = 0
    timings: dict[str, float] = field(default_factory=dict)
    cached_map: dict[str, Any] | None = None

    def img_map(self) -> dict[str, Any]:
        if self.cached_map is not None:
            return self.cached_map
        boxes: list[dict[str, Any]] = []
        for group in self.groups:
            boxes.append(
                {
                    "text": group.text,
                    "target": group.target,
                    "geometry": group.rect.to_dict(),
                    "direction": group.direction,
                }
            )
        return {"boxes": boxes, "groups": [g.to_dict() for g in self.groups]}
