from __future__ import annotations

import math

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from pageglyph.image.analysis import analyze_image
from pageglyph.image.document import deskew, detect_quad, estimate_skew, warp_quad


def _font(size: int):
    try:
        return ImageFont.truetype("/System/Library/Fonts/Hiragino Sans GB.ttc", size)
    except OSError:
        return ImageFont.load_default(size=size)


def test_profile_sharp_page_has_no_blur_flag():
    image = Image.new("RGB", (800, 600), "white")
    draw = ImageDraw.Draw(image)
    for index in range(6):
        draw.text(
            (60, 80 + index * 70), "Sharp text line for analysis.", font=_font(36), fill="black"
        )

    profile = analyze_image(image)

    assert profile.width == 800
    assert "blurry" not in profile.flags
    assert profile.contrast > 80
    assert profile.to_dict()["flags"] == profile.flags


def test_profile_blurred_page_is_flagged():
    image = Image.new("RGB", (800, 600), "white")
    draw = ImageDraw.Draw(image)
    for index in range(6):
        draw.text(
            (60, 80 + index * 70), "Sharp text line for analysis.", font=_font(36), fill="black"
        )
    blurred = Image.fromarray(cv2.GaussianBlur(np.asarray(image), (21, 21), 0))

    profile = analyze_image(blurred)

    assert profile.laplacian_var < 500
    assert "blurry" in profile.flags or "soft_focus" in profile.flags


def test_profile_inverted_polarity_detected():
    image = Image.new("RGB", (800, 600), (20, 20, 20))
    draw = ImageDraw.Draw(image)
    draw.text((60, 200), "Light text on dark background.", font=_font(36), fill="white")

    profile = analyze_image(image)

    assert profile.inverted_polarity is True
    assert "inverted_polarity" in profile.flags


def test_detect_quad_and_warp_rotated_document():
    canvas = Image.new("RGB", (900, 700), (180, 180, 180))
    draw = ImageDraw.Draw(canvas)
    draw.rectangle((200, 150, 700, 550), fill="white", outline="black", width=4)
    rotated = canvas.rotate(8, resample=Image.Resampling.BICUBIC, fillcolor=(180, 180, 180))

    quad = detect_quad(rotated)

    assert quad is not None
    warped = warp_quad(rotated, quad)
    assert warped.width > 300 and warped.height > 200
    # The warped center should be mostly white page interior.
    pixel = warped.convert("L").getpixel((warped.width // 2, warped.height // 2))
    assert pixel > 200


def test_estimate_skew_and_deskew_reduce_angle():
    image = Image.new("RGB", (1000, 700), "white")
    draw = ImageDraw.Draw(image)
    for index in range(5):
        draw.text(
            (80, 100 + index * 100),
            "Horizontal text line for skew estimation.",
            font=_font(34),
            fill="black",
        )
    rotated = image.rotate(-6, resample=Image.Resampling.BICUBIC, fillcolor="white")

    correction = estimate_skew(rotated)
    assert abs(correction) > 2.0

    fixed = deskew(rotated, correction)
    residual = estimate_skew(fixed)
    assert abs(residual) < abs(correction)
    assert abs(residual) < 2.0


def test_estimate_skew_zero_for_level_text():
    image = Image.new("RGB", (1000, 700), "white")
    draw = ImageDraw.Draw(image)
    for index in range(5):
        draw.text(
            (80, 100 + index * 100),
            "Horizontal text line for skew estimation.",
            font=_font(34),
            fill="black",
        )

    assert abs(estimate_skew(image)) < 1.0
    assert deskew(image, 0.0) is image
    assert math.isfinite(float(estimate_skew(image)))
