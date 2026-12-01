"""توليد صور الترحيب وكارت الرانك باستخدام Pillow.

لو عايز خط مخصوص (يدعم العربي بشكل أحسن) حط ملف باسم font.ttf جوه فولدر assets.
"""
from __future__ import annotations

import io
import os
import re

from PIL import Image, ImageDraw, ImageFont, features

try:  # دعم تشكيل الحروف العربية (اختياري)
    import arabic_reshaper

    try:
        from bidi import get_display
    except ImportError:  # الإصدارات القديمة من python-bidi
        from bidi.algorithm import get_display
except ImportError:  # pragma: no cover
    arabic_reshaper = None  # type: ignore[assignment]

ASSETS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")

FONT_PATHS = [
    os.path.join(ASSETS, "font.ttf"),
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansArabic-Bold.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
    "C:/Windows/Fonts/tahomabd.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/Library/Fonts/Arial Bold.ttf",
]

_font_cache: dict[int, ImageFont.ImageFont] = {}
_ARABIC_RE = re.compile(r"[\u0600-\u06FF]")
LANCZOS = Image.Resampling.LANCZOS


def get_font(size: int):
    if size in _font_cache:
        return _font_cache[size]
    font = None
    for path in FONT_PATHS:
        if os.path.isfile(path):
            try:
                font = ImageFont.truetype(path, size)
                break
            except OSError:
                continue
    if font is None:
        try:
            font = ImageFont.load_default(size)
        except TypeError:  # Pillow قديم
            font = ImageFont.load_default()
    _font_cache[size] = font
    return font


try:
    _HAS_RAQM = bool(features.check("raqm"))
except Exception:  # pragma: no cover
    _HAS_RAQM = False


def shape(text: str) -> str:
    """يظبط الحروف العربية عشان تتعرض صح في الصورة.

    لو Pillow عندها raqm بتشكّل وتظبط الاتجاه لوحدها، فمنعمل التشكيل اليدوي إلا لو raqm مش موجود.
    """
    if _HAS_RAQM:
        return text
    if arabic_reshaper is not None and _ARABIC_RE.search(text):
        try:
            return get_display(arabic_reshaper.reshape(text))
        except Exception:
            return text
    return text


def fit_font(draw: ImageDraw.ImageDraw, text: str, max_width: int, start: int, minimum: int = 20):
    size = start
    while size > minimum:
        font = get_font(size)
        if draw.textlength(text, font=font) <= max_width:
            return font
        size -= 2
    return get_font(minimum)


def gradient(width: int, height: int, top: tuple, bottom: tuple) -> Image.Image:
    base = Image.new("RGB", (width, height), top)
    other = Image.new("RGB", (width, height), bottom)
    mask = Image.linear_gradient("L").resize((width, height))
    return Image.composite(other, base, mask)


def circle_avatar(data: bytes, size: int) -> Image.Image:
    avatar = Image.open(io.BytesIO(data)).convert("RGBA").resize((size, size), LANCZOS)
    scale = 4
    mask = Image.new("L", (size * scale, size * scale), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size * scale - 1, size * scale - 1), fill=255)
    avatar.putalpha(mask.resize((size, size), LANCZOS))
    return avatar


def _text_shadow(draw, xy, text, font, fill, anchor="mm"):
    x, y = xy
    draw.text((x + 2, y + 3), text, font=font, fill=(0, 0, 0, 140), anchor=anchor)
    draw.text((x, y), text, font=font, fill=fill, anchor=anchor)


def _to_buffer(img: Image.Image) -> io.BytesIO:
    buf = io.BytesIO()
    img.save(buf, "PNG")
    buf.seek(0)
    return buf


# --------------------------------------------------------------------------- welcome
def welcome_card(avatar_bytes: bytes, name: str, server: str, count: int) -> io.BytesIO:
    width, height = 1000, 420
    img = gradient(width, height, (18, 22, 58), (96, 42, 150)).convert("RGBA")

    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    od.ellipse((-120, -140, 260, 240), fill=(255, 255, 255, 18))
    od.ellipse((760, 230, 1130, 600), fill=(255, 255, 255, 18))
    od.ellipse((820, -90, 1000, 90), fill=(255, 255, 255, 14))
    od.rounded_rectangle((30, 30, width - 30, height - 30), radius=34,
                         fill=(0, 0, 0, 85), outline=(255, 255, 255, 70), width=2)
    img = Image.alpha_composite(img, overlay)

    draw = ImageDraw.Draw(img)
    size = 160
    cx = width // 2
    top = 56
    ring = size + 16
    draw.ellipse((cx - ring // 2, top - 8, cx + ring // 2, top - 8 + ring), fill=(255, 255, 255, 235))
    img.alpha_composite(circle_avatar(avatar_bytes, size), (cx - size // 2, top))

    draw = ImageDraw.Draw(img)
    _text_shadow(draw, (cx, 262), "WELCOME", get_font(54), (255, 255, 255))

    display_name = shape(name)
    name_font = fit_font(draw, display_name, width - 160, 42)
    _text_shadow(draw, (cx, 314), display_name, name_font, (255, 218, 121))

    sub = shape(f"{server}  •  Member #{count}")
    sub_font = fit_font(draw, sub, width - 160, 26)
    draw.text((cx, 360), sub, font=sub_font, fill=(205, 205, 225), anchor="mm")
    return _to_buffer(img)


# ---------------------------------------------------------------------------- rank
def rank_card(
    avatar_bytes: bytes,
    name: str,
    rank: int,
    level: int,
    xp_current: int,
    xp_needed: int,
) -> io.BytesIO:
    width, height = 934, 282
    img = Image.new("RGBA", (width, height), (30, 31, 34, 255))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle((18, 18, width - 18, height - 18), radius=28, fill=(43, 45, 49, 255))
    draw.rounded_rectangle((18, 18, 30, height - 18), radius=6, fill=(124, 58, 237, 255))

    size = 180
    draw.ellipse((46, 49, 46 + size + 8, 49 + size + 8), fill=(124, 58, 237, 255))
    img.alpha_composite(circle_avatar(avatar_bytes, size), (50, 53))
    draw = ImageDraw.Draw(img)

    left = 270
    right = width - 50
    display_name = shape(name)
    name_font = fit_font(draw, display_name, right - left - 280, 40, 22)
    draw.text((left, 88), display_name, font=name_font, fill=(255, 255, 255), anchor="lm")

    draw.text((right, 70), f"RANK #{rank:,}", font=get_font(32), fill=(255, 218, 121), anchor="rm")
    draw.text((right, 112), f"LEVEL {level}", font=get_font(30), fill=(196, 167, 255), anchor="rm")

    draw.text((right, 158), f"{xp_current:,} / {xp_needed:,} XP", font=get_font(24),
              fill=(190, 192, 200), anchor="rm")

    bar_top, bar_bottom = 180, 220
    draw.rounded_rectangle((left, bar_top, right, bar_bottom), radius=20, fill=(72, 75, 82, 255))
    ratio = 0.0 if xp_needed <= 0 else max(0.0, min(1.0, xp_current / xp_needed))
    fill_w = int((right - left) * ratio)
    if fill_w >= 20:
        draw.rounded_rectangle((left, bar_top, left + fill_w, bar_bottom), radius=20, fill=(124, 58, 237, 255))
    elif fill_w > 0:
        draw.rounded_rectangle((left, bar_top, left + 20, bar_bottom), radius=20, fill=(124, 58, 237, 255))
    draw.text((left, 240), f"{int(ratio * 100)}%", font=get_font(22), fill=(190, 192, 200), anchor="lm")
    return _to_buffer(img)
