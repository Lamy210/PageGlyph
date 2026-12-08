from __future__ import annotations

from PIL import Image

from pageglyph.config import ImageSettings
from pageglyph.core.types import Rect, TextGroup, TextLine
from pageglyph.image.inpaint import remove_text
from pageglyph.image.render import _wrap_horizontal, draw_groups, font_for


def make_group(text, target, rect):
    line = TextLine(text=text, rect=rect)
    return TextGroup(lines=[line], text=text, rect=rect, target=target)


def test_flat_bubble_is_filled_without_smudging():
    import numpy as np

    image = np.full((200, 200, 3), 255, dtype=np.uint8)
    group = make_group("source", "target", Rect(50, 50, 100, 40))
    mask = np.zeros((200, 200), dtype=np.uint8)
    from pageglyph.image.inpaint import build_mask

    mask = build_mask(image.shape[:2], group.lines, 2, image=image)
    image[mask > 0] = (0, 0, 0)
    result = remove_text(image, [group], ImageSettings(mask_dilation=2))
    assert result[70, 100].tolist() == [255, 255, 255]


def test_draw_groups_keeps_text_inside_image():
    image = Image.new("RGB", (300, 200), "white")
    group = make_group(
        "あ" * 40, "A much longer translated sentence that must wrap", Rect(20, 20, 200, 100)
    )
    draw_groups(image, [group], ImageSettings(min_font_size=8), target_lang="en")
    assert group.target_rect is not None
    assert group.target_rect.x >= 0
    assert group.target_rect.right <= 300
    assert group.target_rect.bottom <= 200


def test_wrap_horizontal_wraps_long_text():
    font = font_for(ImageSettings(), 20, cjk=False)
    lines = _wrap_horizontal("one two three four five six seven", font, 80)
    assert len(lines) > 1
    assert all(line for line in lines)


def test_wrap_cjk_by_character():
    font = font_for(ImageSettings(), 20, cjk=True)
    lines = _wrap_horizontal("日本語のテキストを折り返します", font, 60)
    assert len(lines) > 1


def test_horizontal_translation_of_vertical_column_gets_bubble_width():
    from pageglyph.image.render import _expand_to_bubble

    image = Image.new("RGB", (400, 400), (238, 235, 226))
    from PIL import ImageDraw

    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((50, 40, 300, 360), radius=20, fill="white", outline="black", width=3)
    draw.text((150, 80), "あ", fill="black")
    group = make_group("あ" * 6, "It is vertical writing", Rect(150, 80, 30, 200))
    target = _expand_to_bubble(image, group.rect)
    assert target.width > group.rect.width * 3


def test_glyph_mask_keeps_dark_text_and_drops_background():
    import numpy as np

    from pageglyph.image.inpaint import _glyph_mask

    region = np.full((60, 120, 3), 255, dtype=np.uint8)
    region[20:40, 50:70] = 0
    mask = _glyph_mask(region)
    assert mask[30, 60] == 255
    assert mask[2, 2] == 0


def test_glyph_mask_keeps_light_text_on_dark_bubble():
    import numpy as np

    from pageglyph.image.inpaint import _glyph_mask

    region = np.zeros((60, 120, 3), dtype=np.uint8)
    region[20:40, 50:70] = 255
    mask = _glyph_mask(region)
    assert mask[30, 60] == 255
    assert mask[2, 2] == 0


def test_build_mask_does_not_erase_uniform_bubble_background():
    import cv2
    import numpy as np

    from pageglyph.image.inpaint import build_mask

    image = np.full((80, 160, 3), 255, dtype=np.uint8)
    cv2.rectangle(image, (60, 30), (80, 50), (0, 0, 0), -1)
    line = TextLine(text="x", rect=Rect(20, 20, 100, 40))
    mask = build_mask(image.shape[:2], [line], 0, image=image)
    assert mask[40, 70] == 255
    assert mask[22, 22] == 0
