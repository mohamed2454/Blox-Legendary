"""عملة X — الثوابت وتعريف الأدوات (مشتركة بين المتجر واللعبة)."""
from __future__ import annotations

from typing import Optional

XCOIN = "💠"          # رمز العملة
XNAME = "X"
DEFAULT_RATE = 1000   # كام 🪙 بيساووا 1 X (قابل للتغيير من /x-setup)
ROULETTE_X_REWARD = 1  # جايزة الفائز في الروليت (X)

# الأدوات اللي بتتباع بـ X وبتشتغل في الروليت
ITEMS: dict[str, dict] = {
    "shield": {
        "name": "حماية", "emoji": "🛡️", "price": 2,
        "desc": "تصد إقصائك مرة واحدة (حتى لو من قنبلة) وبتتستهلك.",
        "aliases": ["shield", "protection", "حماية", "حمايه"],
    },
    "armor": {
        "name": "درع", "emoji": "🦺", "price": 3,
        "desc": "بيقلل احتمال إقصائك للنص طول لعبة روليت كاملة (للعبة واحدة).",
        "aliases": ["armor", "armour", "درع"],
    },
    "revive": {
        "name": "إنعاش", "emoji": "💖", "price": 3,
        "desc": "لو اتقصيت بترجع اللعبة في الجولة اللي بعدها (مرة واحدة).",
        "aliases": ["revive", "انعاش", "إنعاش"],
    },
    "bomb": {
        "name": "قنبلة", "emoji": "💣", "price": 4,
        "desc": "تقصي لاعب تختاره فوراً في أي جولة (الحماية بتصدها).",
        "aliases": ["bomb", "قنبلة", "قنبله"],
    },
}


def fmt_x(n: int) -> str:
    return f"**{n:,}** {XCOIN} {XNAME}"


def find_item(text: str) -> Optional[str]:
    """يرجع مفتاح الأداة من اسمها (عربي/إنجليزي)."""
    t = text.strip().lower()
    for key, data in ITEMS.items():
        if t == key or t in (a.lower() for a in data["aliases"]):
            return key
    return None
