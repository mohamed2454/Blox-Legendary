from __future__ import annotations

import os
import re
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

COIN = "🪙"

# ----------------------------------------------------------------- هوية السيرفر
BRAND = "X Bot"
PREFIX = "--"
ASSETS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")


def asset_path(name: str) -> str:
    return os.path.join(ASSETS_DIR, name)


def asset_file(name: str) -> discord.File:
    """يرجع ملف جديد من فولدر assets (لازم ملف جديد في كل إرسال)."""
    return discord.File(asset_path(name), filename=name)


class Colors:
    MAIN = 0x7C3AED
    SUCCESS = 0x57F287
    ERROR = 0xED4245
    WARN = 0xFEE75C
    GOLD = 0xF1C40F
    PINK = 0xEB459E
    DARK = 0x2B2D31
    GRAY = 0x95A5A6


_DURATION_RE = re.compile(r"(\d+)([wdhms])")
_UNITS = {"w": 604800, "d": 86400, "h": 3600, "m": 60, "s": 1}


def parse_duration(text: str) -> Optional[int]:
    """يحول نص زي 1h30m أو 2d أو 45s لعدد ثواني. يرجع None لو الصيغة غلط."""
    cleaned = text.strip().lower().replace(" ", "")
    if not cleaned:
        return None
    matches = _DURATION_RE.findall(cleaned)
    if not matches or "".join(f"{n}{u}" for n, u in matches) != cleaned:
        return None
    return sum(int(n) * _UNITS[u] for n, u in matches)


def format_seconds(seconds: int) -> str:
    """عدد ثواني لنص عربي مفهوم."""
    seconds = int(seconds)
    parts = []
    for name, size in (("يوم", 86400), ("ساعة", 3600), ("دقيقة", 60), ("ثانية", 1)):
        value, seconds = divmod(seconds, size)
        if value:
            parts.append(f"{value} {name}")
    return " و".join(parts[:3]) if parts else "0 ثانية"


def ts(epoch: float, style: str = "R") -> str:
    """تنسيق الوقت التفاعلي بتاع ديسكورد."""
    return f"<t:{int(epoch)}:{style}>"


def fmt_num(n: int) -> str:
    return f"{n:,}"


def make_embed(
    title: Optional[str] = None,
    description: Optional[str] = None,
    color: int = Colors.MAIN,
) -> discord.Embed:
    return discord.Embed(title=title, description=description, color=color)


# ----------------------------------------------------- صلاحيات الأوامر الحساسة
async def check_sensitive_member(
    bot: commands.Bot, guild: discord.Guild, member: discord.Member, fallback_perm: str
) -> bool:
    """لو في رتب محددة للأوامر الحساسة، مسموح لصاحب السيرفر وأصحاب الرتب دي بس.
    ولو مفيش رتب محددة، بيرجع لصلاحيات ديسكورد الافتراضية."""
    if member.id == guild.owner_id:
        return True
    configured = await bot.db.get_sensitive_roles(guild.id)  # type: ignore[attr-defined]
    valid_roles = {rid for rid in configured if guild.get_role(rid) is not None}
    if valid_roles:
        return any(r.id in valid_roles for r in member.roles)
    return bool(getattr(member.guild_permissions, fallback_perm, False))


def sensitive_check(fallback_perm: str = "manage_guild"):
    async def predicate(ctx: commands.Context) -> bool:
        if ctx.guild is None or not isinstance(ctx.author, discord.Member):
            raise commands.NoPrivateMessage()
        if not await check_sensitive_member(ctx.bot, ctx.guild, ctx.author, fallback_perm):
            raise commands.CheckFailure("الأمر ده متاح لرتب معينة بس في السيرفر.")
        return True

    return commands.check(predicate)


def app_sensitive_check(fallback_perm: str = "manage_guild"):
    async def predicate(interaction: discord.Interaction) -> bool:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            raise app_commands.NoPrivateMessage()
        if not await check_sensitive_member(interaction.client, interaction.guild, interaction.user, fallback_perm):  # type: ignore[arg-type]
            raise app_commands.CheckFailure("الأمر ده متاح لرتب معينة بس في السيرفر.")
        return True

    return app_commands.check(predicate)