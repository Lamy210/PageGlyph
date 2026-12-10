"""Image quality analysis for routing (blur, contrast, noise, polarity).

Metrics are computed on a normalized grayscale copy (long side ~1000px) so
thresholds are scale-stable.  They produce advisory flags only; nothing here
rejects an image or alters the default OCR path.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image


@dataclass
class ImageProfile:
    width: int
    height: int
    megapixels: float
    aspect: float
    mean_luminance: float
    contrast: float
    laplacian_var: float
    laplacian_var_normalized: float
    edge_density: float
    rectangular_regions: int
    top_band_mean: float
    top_band_std: float
    noise_proxy: float
    dark_pixel_ratio: float
    inverted_polarity: bool
    flags: list[str]

    def to_dict(self) -> dict[str, object]:
        return {
            "width": self.width,
            "height": self.height,
            "megapixels": round(self.megapixels, 3),
            "aspect": round(self.aspect, 3),
            "meanLuminance": round(self.mean_luminance, 1),
            "contrast": round(self.contrast, 1),
            "laplacianVar": round(self.laplacian_var, 1),
            "laplacianVarNormalized": round(self.laplacian_var_normalized, 6),
            "edgeDensity": round(self.edge_density, 4),
            "rectangularRegions": self.rectangular_regions,
            "topBandMean": round(self.top_band_mean, 1),
            "topBandStd": round(self.top_band_std, 1),
            "noiseProxy": round(self.noise_proxy, 2),
            "darkPixelRatio": round(self.dark_pixel_ratio, 4),
            "invertedPolarity": self.inverted_polarity,
            "flags": list(self.flags),
        }


def _normalized_gray(image: Image.Image) -> np.ndarray:
    rgb = np.asarray(image.convert("RGB"))
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    longest = max(gray.shape)
    if longest > 1000:
        scale = 1000 / longest
        gray = cv2.resize(
            gray,
            (max(1, round(gray.shape[1] * scale)), max(1, round(gray.shape[0] * scale))),
            interpolation=cv2.INTER_AREA,
        )
    return gray


def analyze_image(image: Image.Image) -> ImageProfile:
    gray = _normalized_gray(image)
    lap_var = float(cv2.Laplacian(gray, cv2.CV_64F, ksize=3).var())
    edges = cv2.Canny(gray, 50, 150)
    edge_density = float(np.count_nonzero(edges)) / gray.size
    contours, _h = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    min_area = gray.size * 0.008
    rectangular = 0
    for contour in sorted(contours, key=cv2.contourArea, reverse=True)[:20]:
        if cv2.contourArea(contour) < min_area:
            continue
        approx = cv2.approxPolyDP(contour, 0.02 * cv2.arcLength(contour, True), True)
        # Rounded rectangles (speech bubbles, cards) approximate to >4 points.
        # Require high extent so circles (rolls, wheels) do not count.
        _x, _y, bw, bh = cv2.boundingRect(contour)
        extent = cv2.contourArea(contour) / max(1, bw * bh)
        if 4 <= len(approx) <= 10 and cv2.isContourConvex(approx) and extent >= 0.85:
            rectangular += 1
    top_strip = gray[: max(1, int(gray.shape[0] * 0.12)), :]
    top_band_mean = float(top_strip.mean())
    top_band_std = float(top_strip.std())
    _otsu, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    # Contrast as the Otsu class-mean difference: percentile ranges collapse
    # when ink covers <5% of pixels (sparse text), class means do not.
    dark_mean = float(gray[binary == 0].mean()) if np.any(binary == 0) else 0.0
    light_mean = float(gray[binary > 0].mean()) if np.any(binary > 0) else 255.0
    contrast = abs(light_mean - dark_mean)
    denoised = cv2.medianBlur(gray, 3)
    noise_proxy = float((gray.astype(np.float32) - denoised.astype(np.float32)).std())
    dark_ratio = float(np.count_nonzero(binary == 0)) / binary.size
    border = np.concatenate([gray[0, :], gray[-1, :], gray[:, 0], gray[:, -1]])
    inverted = float(np.median(border)) < 90

    flags: list[str] = []
    if lap_var < 100:
        flags.append("blurry")
    elif lap_var < 500:
        flags.append("soft_focus")
    if contrast < 80:
        flags.append("low_contrast")
    if noise_proxy > 12 and edge_density > 0.15:
        flags.append("noisy")
    if edge_density < 0.005:
        flags.append("very_low_detail")
    if inverted:
        flags.append("inverted_polarity")

    width, height = image.size
    return ImageProfile(
        width=width,
        height=height,
        megapixels=width * height / 1_000_000,
        aspect=round(width / max(1, height), 4),
        mean_luminance=float(gray.mean()),
        contrast=contrast,
        laplacian_var=lap_var,
        laplacian_var_normalized=lap_var / max(contrast, 1.0) ** 2,
        edge_density=edge_density,
        rectangular_regions=rectangular,
        top_band_mean=top_band_mean,
        top_band_std=top_band_std,
        noise_proxy=noise_proxy,
        dark_pixel_ratio=dark_ratio,
        inverted_polarity=inverted,
        flags=flags,
    )
