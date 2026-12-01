from __future__ import annotations

import asyncio
import logging
import random
import time
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from utils import imaging
from utils.helpers import Colors, app_sensitive_check, fmt_num

log = logging.getLogger("legend.levels")

XP_COOLDOWN = 60  # ثانية بين كل مرة بياخد فيها العضو XP


def xp_for_level(level: int) -> int:
    """كام XP محتاج عشان تنتقل من المستوى ده للي بعده."""
    return 5 * level * level + 50 * level + 100


def level_from_xp(total: int) -> tuple[int, int, int]:
    """يرجع (المستوى، XP الحالي جوه المستوى، XP المطلوب للمستوى الجاي)."""
    level, remaining = 0, max(0, total)
    while remaining >= xp_for_level(level):
        remaining -= xp_for_level(level)
        level += 1
    return level, remaining, xp_for_level(level)


class Levels(commands.Cog):
    """نظام المستويات: XP من الرسائل، كارت رانك بصورة، ليدربورد، رتب مستويات."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._cooldowns: dict[tuple[int, int], float] = {}

    levels = app_commands.Group(
        name="levels",
        description="إعدادات نظام المستويات",
        guild_only=True,
        default_permissions=discord.Permissions(manage_guild=True),
    )

    # --------------------------------------------------------------- listener
    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.author.bot or not message.guild or not isinstance(message.author, discord.Member):
            return
        db = self.bot.db
        guild = message.guild
        if await db.get_setting(guild.id, "levels_enabled", "1") != "1":
            return

        key = (guild.id, message.author.id)
        now = time.time()
        if now - self._cooldowns.get(key, 0) < XP_COOLDOWN:
            return
        self._cooldowns[key] = now

        gain = random.randint(15, 25)
        new_total = await db.add_xp(guild.id, message.author.id, gain)
        old_level = level_from_xp(new_total - gain)[0]
        new_level = level_from_xp(new_total)[0]
        if new_level > old_level:
            await self.on_level_up(message, new_level)

    async def on_level_up(self, message: discord.Message, level: int) -> None:
        guild = message.guild
        member = message.author
        assert guild is not None and isinstance(member, discord.Member)

        rows = await self.bot.db.fetchall(
            "SELECT role_id FROM level_roles WHERE guild_id=? AND level<=?", (guild.id, level)
        )
        gained = []
        for r in rows:
            role = guild.get_role(r["role_id"])
            if role and role not in member.roles and not role.managed and role < guild.me.top_role:
                try:
                    await member.add_roles(role, reason=f"وصل للمستوى {level}")
                    gained.append(role.mention)
                except discord.HTTPException:
                    pass

        channel_id = await self.bot.db.get_int(guild.id, "level_channel")
        channel = guild.get_channel(channel_id) if channel_id else message.channel
        text = f"🎉 مبروك {member.mention}! وصلت **المستوى {level}** 🚀"
        if gained:
            text += f"\n🎁 رتبة جديدة: {' '.join(gained)}"
        try:
            await channel.send(text)  # type: ignore[union-attr]
        except (discord.HTTPException, AttributeError):
            pass

    # --------------------------------------------------------------- commands
    @commands.hybrid_command(name="rank", aliases=["رانك", "مستوى", "level"], description="شوف كارت مستواك")
    @app_commands.describe(member="العضو (الافتراضي: إنت)")
    @commands.guild_only()
    async def rank(self, ctx: commands.Context, member: Optional[discord.Member] = None) -> None:
        assert ctx.guild is not None
        target = member or ctx.author
        if target.bot:
            await ctx.send("🤖 البوتات ملهاش مستويات.", ephemeral=True)
            return
        await ctx.defer()
        db = self.bot.db
        row = await db.fetchone("SELECT xp FROM levels WHERE guild_id=? AND user_id=?", (ctx.guild.id, target.id))
        total = int(row["xp"]) if row else 0
        pos = await db.fetchone(
            "SELECT COUNT(*) + 1 AS pos FROM levels WHERE guild_id=? AND xp>?", (ctx.guild.id, total)
        )
        level, current, needed = level_from_xp(total)
        avatar = await target.display_avatar.with_size(256).with_format("png").read()
        buf = await asyncio.to_thread(
            imaging.rank_card, avatar, target.display_name, int(pos["pos"]) if pos else 1, level, current, needed
        )
        await ctx.send(file=discord.File(buf, filename="rank.png"))

    @commands.hybrid_command(
        name="leaderboard", aliases=["top", "lb", "توب", "الترتيب"], description="أكتر الأعضاء تفاعلاً في السيرفر"
    )
    @commands.guild_only()
    async def leaderboard(self, ctx: commands.Context) -> None:
        assert ctx.guild is not None
        rows = await self.bot.db.fetchall(
            "SELECT user_id, xp, messages FROM levels WHERE guild_id=? ORDER BY xp DESC LIMIT 10", (ctx.guild.id,)
        )
        if not rows:
            await ctx.send("لسه مفيش حد اتكلم 💤", ephemeral=True)
            return
        medals = ["🥇", "🥈", "🥉"]
        lines = []
        for i, r in enumerate(rows):
            lvl = level_from_xp(r["xp"])[0]
            prefix = medals[i] if i < 3 else f"**{i + 1}.**"
            lines.append(f"{prefix} <@{r['user_id']}> — المستوى **{lvl}** • {fmt_num(r['xp'])} XP • {fmt_num(r['messages'])} رسالة")
        embed = discord.Embed(title=f"🏆 ليدربورد {ctx.guild.name}", description="\n".join(lines), color=Colors.GOLD)
        if ctx.guild.icon:
            embed.set_thumbnail(url=ctx.guild.icon.url)
        await ctx.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())

    @levels.command(name="setrole", description="رتبة تتعطى تلقائياً عند الوصول لمستوى معين")
    @app_commands.describe(level="المستوى", role="الرتبة")
    @app_sensitive_check("manage_guild")
    async def setrole(
        self, interaction: discord.Interaction, level: app_commands.Range[int, 1, 500], role: discord.Role
    ) -> None:
        assert interaction.guild is not None
        if role.managed or role >= interaction.guild.me.top_role:
            await interaction.response.send_message("⚠️ الرتبة دي أعلى من رتبتي أو خاصة بنظام تاني.", ephemeral=True)
            return
        await self.bot.db.execute(
            "INSERT INTO level_roles(guild_id, level, role_id) VALUES(?,?,?) "
            "ON CONFLICT(guild_id, level) DO UPDATE SET role_id=excluded.role_id",
            (interaction.guild.id, level, role.id),
        )
        await interaction.response.send_message(f"✅ العضو اللي يوصل للمستوى **{level}** هياخد {role.mention}.", ephemeral=True)

    @levels.command(name="removerole", description="حذف رتبة مستوى")
    @app_sensitive_check("manage_guild")
    async def removerole(self, interaction: discord.Interaction, level: app_commands.Range[int, 1, 500]) -> None:
        assert interaction.guild is not None
        n = await self.bot.db.execute("DELETE FROM level_roles WHERE guild_id=? AND level=?", (interaction.guild.id, level))
        await interaction.response.send_message("✅ تم الحذف." if n else "⚠️ مفيش رتبة للمستوى ده.", ephemeral=True)

    @levels.command(name="roles", description="عرض رتب المستويات")
    @app_sensitive_check("manage_guild")
    async def roles(self, interaction: discord.Interaction) -> None:
        assert interaction.guild is not None
        rows = await self.bot.db.fetchall(
            "SELECT level, role_id FROM level_roles WHERE guild_id=? ORDER BY level", (interaction.guild.id,)
        )
        text = "\n".join(f"المستوى **{r['level']}** ← <@&{r['role_id']}>" for r in rows) or "مفيش رتب مستويات متحددة."
        await interaction.response.send_message(embed=discord.Embed(title="🎖️ رتب المستويات", description=text, color=Colors.MAIN), ephemeral=True)

    @levels.command(name="channel", description="روم إعلانات الوصول لمستوى جديد (سيبه فاضي = نفس روم الرسالة)")
    @app_sensitive_check("manage_guild")
    async def channel(self, interaction: discord.Interaction, channel: Optional[discord.TextChannel] = None) -> None:
        assert interaction.guild is not None
        await self.bot.db.set_setting(interaction.guild.id, "level_channel", channel.id if channel else None)
        await interaction.response.send_message(
            f"✅ إعلانات المستويات في {channel.mention}." if channel else "✅ الإعلانات هتتبعت في نفس روم الرسالة.",
            ephemeral=True,
        )

    @levels.command(name="toggle", description="تشغيل/إيقاف نظام المستويات")
    @app_sensitive_check("manage_guild")
    async def toggle(self, interaction: discord.Interaction, enabled: bool) -> None:
        assert interaction.guild is not None
        await self.bot.db.set_setting(interaction.guild.id, "levels_enabled", "1" if enabled else "0")
        await interaction.response.send_message("🟢 تم تشغيل المستويات." if enabled else "🔴 تم إيقاف المستويات.", ephemeral=True)

    @levels.command(name="reset", description="تصفير مستوى عضو")
    @app_sensitive_check("manage_guild")
    async def reset(self, interaction: discord.Interaction, member: discord.Member) -> None:
        assert interaction.guild is not None
        await self.bot.db.execute("DELETE FROM levels WHERE guild_id=? AND user_id=?", (interaction.guild.id, member.id))
        await interaction.response.send_message(f"✅ تم تصفير مستوى {member.mention}.", ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Levels(bot))