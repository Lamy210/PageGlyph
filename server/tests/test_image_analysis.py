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


def test_detect_quad_recovers_rotated_and_perspective_documents():
    import cv2 as _cv2
    import numpy as np
    from PIL import Image as _Image

    from pageglyph.image.document import detect_quad, quad_iou

    def iou_for(image, gt):
        detected = detect_quad(image)
        assert detected is not None
        return quad_iou(gt, detected)

    # Rotation by +12 degrees (PIL, CCW) of an axis-aligned document.
    canvas = _Image.new("RGB", (900, 700), (160, 160, 160))
    draw = ImageDraw.Draw(canvas)
    draw.rectangle((200, 150, 700, 550), fill="white", outline="black", width=4)
    rotated = canvas.rotate(12, resample=_Image.Resampling.BICUBIC, fillcolor=(160, 160, 160))
    # GT corners rotated about the image center by +12 degrees (PIL direction).
    import math

    def rot(point):
        cx, cy = 450.0, 350.0
        angle = math.radians(12)
        x, y = point[0] - cx, point[1] - cy
        # PIL rotate is counter-clockwise in image coordinates (y down):
        return (
            cx + x * math.cos(angle) + y * math.sin(angle),
            cy - x * math.sin(angle) + y * math.cos(angle),
        )

    gt = tuple(rot(p) for p in [(200, 150), (700, 150), (700, 550), (200, 550)])
    assert iou_for(rotated, gt) > 0.85

    # Perspective: warp the document corners inward on one side.
    src = np.array([[200, 150], [700, 150], [700, 550], [200, 550]], dtype=np.float32)
    dst = np.array([[260, 190], [720, 130], [660, 580], [180, 520]], dtype=np.float32)
    matrix = _cv2.getPerspectiveTransform(src, dst)
    warped = _cv2.warpPerspective(
        np.asarray(canvas),
        matrix,
        (900, 700),
        borderMode=_cv2.BORDER_CONSTANT,
        borderValue=(160, 160, 160),
    )
    perspective_gt = tuple((float(x), float(y)) for x, y in dst)
    assert iou_for(_Image.fromarray(warped), perspective_gt) > 0.85
