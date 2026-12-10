"""Image decoding, validation and encoding."""

from __future__ import annotations

import base64
import binascii
import hashlib
import io
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

from PIL import Image, ImageOps

MAX_PIXELS = 60_000_000  # ~60 MP; guards decompression bombs
Image.MAX_IMAGE_PIXELS = MAX_PIXELS


class ImageDecodeError(ValueError):
    pass


def sniff_image_type(data: bytes) -> str | None:
    """Return an image media type from magic bytes, or None.

    Some CDNs omit Content-Type on image responses, so the fetcher cannot rely
    on the header alone.
    """
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if len(data) >= 12 and data[4:8] == b"ftyp" and data[8:12] in {b"avif", b"avis"}:
        return "image/avif"
    if data.startswith(b"BM"):
        return "image/bmp"
    if data.startswith((b"II*\x00", b"MM\x00*")):
        return "image/tiff"
    return None


@dataclass
class DecodedImage:
    image: Image.Image
    raw: bytes
    media_type: str
    width: int
    height: int

    @cached_property
    def content_digest(self) -> str:
        """Stable identity for cache keys.

        Source bytes are used when available.  In-memory images (rendered PDF
        pages, decoded frames) have no source bytes, so their pixels are hashed
        instead; otherwise every page would share the empty ``raw`` buffer and
        collide in the OCR and rendered-image caches.  The digest is cached:
        do not mutate ``image`` after first access.
        """
        hasher = hashlib.sha256()
        if self.raw:
            hasher.update(b"raw\0")
            hasher.update(self.raw)
        else:
            hasher.update(b"pixels\0")
            hasher.update(f"{self.width}x{self.height}:{self.image.mode}".encode())
            hasher.update(b"\0")
            exif = self.image.info.get("exif")
            if exif:
                hasher.update(b"exif\0")
                hasher.update(exif if isinstance(exif, bytes) else repr(exif).encode())
                hasher.update(b"\0")
            icc = self.image.info.get("icc_profile")
            if icc:
                hasher.update(b"icc\0")
                hasher.update(icc if isinstance(icc, bytes) else repr(icc).encode())
                hasher.update(b"\0")
            if self.image.mode == "P":
                palette = self.image.getpalette()
                if palette:
                    hasher.update(bytes(palette))
                    hasher.update(b"\0")
            transparency = self.image.info.get("transparency")
            if transparency is not None:
                hasher.update(repr(transparency).encode())
                hasher.update(b"\0")
            hasher.update(self.image.tobytes())
        return hasher.hexdigest()


def decode_image(data: str | bytes, *, max_bytes: int = 40 * 1024 * 1024) -> DecodedImage:
    """Decode bytes, a data URI, base64 text, or a local file path."""
    raw: bytes
    if isinstance(data, str):
        value = data.strip()
        if value.startswith("data:"):
            try:
                header, payload = value.split(",", 1)
                raw = base64.b64decode(payload, validate=False)
                media = header[5:].split(";", 1)[0] or "application/octet-stream"
            except (ValueError, binascii.Error) as exc:
                raise ImageDecodeError("invalid data URI") from exc
        elif value.startswith(("http://", "https://")):
            raise ImageDecodeError("remote image URLs are not fetched by the server")
        elif Path(value).is_file():
            path = Path(value)
            if path.stat().st_size > max_bytes:
                raise ImageDecodeError("image file is too large")
            raw = path.read_bytes()
            media = ""
        else:
            try:
                raw = base64.b64decode(value, validate=False)
                media = ""
            except (ValueError, binascii.Error) as exc:
                raise ImageDecodeError("expected a data URI, base64 image or file path") from exc
    else:
        raw = data
        media = ""

    if len(raw) > max_bytes:
        raise ImageDecodeError(f"image exceeds {max_bytes // (1024 * 1024)} MB limit")
    if not raw:
        raise ImageDecodeError("empty image")
    try:
        image = Image.open(io.BytesIO(raw))
        if image.width * image.height > MAX_PIXELS:
            raise ImageDecodeError("image has too many pixels")
        image.load()
    except Exception as exc:
        if isinstance(exc, ImageDecodeError):
            raise
        raise ImageDecodeError(f"unsupported or corrupt image: {exc}") from exc
    image = ImageOps.exif_transpose(image)
    if image.width * image.height > MAX_PIXELS:
        raise ImageDecodeError("image has too many pixels")
    if not media:
        media = Image.MIME.get(image.format or "", "image/png")
    return DecodedImage(
        image=image, raw=raw, media_type=media, width=image.width, height=image.height
    )


def encode_image(image: Image.Image, *, fmt: str = "jpeg", quality: int = 90) -> tuple[bytes, str]:
    fmt = fmt.lower()
    buffer = io.BytesIO()
    if fmt in {"jpg", "jpeg"}:
        if image.mode in {"RGBA", "LA", "P"}:
            background = Image.new("RGB", image.size, (255, 255, 255))
            rgba = image.convert("RGBA")
            background.paste(rgba, mask=rgba.getchannel("A"))
            image = background
        elif image.mode != "RGB":
            image = image.convert("RGB")
        image.save(buffer, format="JPEG", quality=quality, optimize=True, progressive=True)
        return buffer.getvalue(), "image/jpeg"
    if fmt == "webp":
        image.save(buffer, format="WEBP", quality=quality, method=4)
        return buffer.getvalue(), "image/webp"
    image.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue(), "image/png"


def orientation_of(image: Image.Image) -> str:
    return "portrait" if image.height >= image.width else "landscape"
