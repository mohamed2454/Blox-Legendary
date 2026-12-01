from __future__ import annotations

import asyncio
import logging
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from utils.helpers import Colors, sensitive_check

log = logging.getLogger("legend.roles")


def role_error(ctx: commands.Context, role: discord.Role) -> Optional[str]:
    """يتأكد إن الرتبة تنفع يتعامل معاها (هرمية الرتب + رتب البوتات)."""
    guild = ctx.guild
    author = ctx.author
    assert guild is not None and isinstance(author, discord.Member)
    if role.is_default():
        return "مينفعش تتعامل مع رتبة @everyone."
    if role.managed:
        return "الرتبة دي خاصة ببوت أو بنظام تاني ومينفعش تتعدل."
    if role >= guild.me.top_role:
        return "الرتبة دي أعلى من رتبة البوت أو زيها. ارفع رتبة البوت فوقها الأول."
    if author.id != guild.owner_id and role >= author.top_role:
        return "الرتبة دي أعلى منك أو زيك في الترتيب."
    return None


def member_error(ctx: commands.Context, member: discord.Member) -> Optional[str]:
    guild = ctx.guild
    author = ctx.author
    assert guild is not None and isinstance(author, discord.Member)
    if member.id == guild.owner_id and author.id != guild.owner_id:
        return "مينفعش تعدل رتب صاحب السيرفر."
    if author.id != guild.owner_id and member.id != author.id and member.top_role >= author.top_role:
        return "رتبة العضو ده أعلى منك أو زيك."
    if member.top_role >= guild.me.top_role and member.id != guild.me.id:
        return "رتبة العضو ده أعلى من رتبة البوت."
    return None


class Roles(commands.Cog):
    """أوامر الرتب: إضافة، إزالة، إنشاء، حذف، إعطاء للكل، ومعلومات."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    # ------------------------------------------------------------ add / remove
    @commands.hybrid_command(
        name="addrole",
        aliases=["اضافة_رتبة", "اعطاء_رتبة", "رتبة"],
        description="إعطاء رتبة لعضو",
    )
    @app_commands.describe(member="العضو", role="الرتبة")
    @commands.guild_only()
    @sensitive_check("manage_roles")
    @commands.bot_has_permissions(manage_roles=True)
    async def addrole(self, ctx: commands.Context, member: discord.Member, *, role: discord.Role) -> None:
        if err := role_error(ctx, role) or member_error(ctx, member):
            await ctx.send(f"❌ {err}", ephemeral=True)
            return
        if role in member.roles:
            await ctx.send(f"⚠️ {member.mention} معاه الرتبة {role.mention} بالفعل.", ephemeral=True)
            return
        await member.add_roles(role, reason=f"بواسطة {ctx.author}")
        await ctx.send(
            embed=discord.Embed(description=f"✅ تم إعطاء {role.mention} لـ {member.mention}", color=Colors.SUCCESS),
            allowed_mentions=discord.AllowedMentions.none(),
        )

    @commands.hybrid_command(
        name="removerole",
        aliases=["ازالة_رتبة", "سحب_رتبة"],
        description="سحب رتبة من عضو",
    )
    @app_commands.describe(member="العضو", role="الرتبة")
    @commands.guild_only()
    @sensitive_check("manage_roles")
    @commands.bot_has_permissions(manage_roles=True)
    async def removerole(self, ctx: commands.Context, member: discord.Member, *, role: discord.Role) -> None:
        if err := role_error(ctx, role) or member_error(ctx, member):
            await ctx.send(f"❌ {err}", ephemeral=True)
            return
        if role not in member.roles:
            await ctx.send(f"⚠️ {member.mention} معندوش الرتبة {role.mention}.", ephemeral=True)
            return
        await member.remove_roles(role, reason=f"بواسطة {ctx.author}")
        await ctx.send(
            embed=discord.Embed(description=f"✅ تم سحب {role.mention} من {member.mention}", color=Colors.WARN),
            allowed_mentions=discord.AllowedMentions.none(),
        )

    # ------------------------------------------------------------ bulk
    async def _bulk(self, ctx: commands.Context, role: discord.Role, add: bool, target: str) -> None:
        assert ctx.guild is not None
        if err := role_error(ctx, role):
            await ctx.send(f"❌ {err}", ephemeral=True)
            return
        await ctx.defer()
        if target == "bots":
            pool = [m for m in ctx.guild.members if m.bot]
        elif target == "humans":
            pool = [m for m in ctx.guild.members if not m.bot]
        else:
            pool = list(ctx.guild.members)
        todo = [m for m in pool if (role not in m.roles) == add]
        if not todo:
            await ctx.send("⚠️ مفيش حد محتاج تغيير.", ephemeral=True)
            return

        done = failed = 0
        for member in todo:
            try:
                if add:
                    await member.add_roles(role, reason=f"{ctx.author}: إعطاء جماعي")
                else:
                    await member.remove_roles(role, reason=f"{ctx.author}: سحب جماعي")
                done += 1
            except discord.HTTPException:
                failed += 1
            await asyncio.sleep(0.4)
        verb = "إعطاء" if add else "سحب"
        text = f"✅ تم {verb} {role.mention} لـ **{done}** عضو."
        if failed:
            text += f"\n⚠️ فشل مع **{failed}** عضو."
        await ctx.send(embed=discord.Embed(description=text, color=Colors.SUCCESS), allowed_mentions=discord.AllowedMentions.none())

    @commands.hybrid_command(
        name="roleall",
        aliases=["رتبة_للكل"],
        description="إعطاء رتبة لكل الأعضاء (أو البشر/البوتات بس)",
    )
    @app_commands.describe(role="الرتبة", target="الكل / البشر فقط / البوتات فقط")
    @commands.guild_only()
    @sensitive_check("administrator")
    @commands.bot_has_permissions(manage_roles=True)
    async def roleall(
        self, ctx: commands.Context, role: discord.Role, target: Optional[str] = "humans"
    ) -> None:
        target = (target or "humans").lower()
        if target not in ("all", "humans", "bots"):
            await ctx.send("❌ الهدف لازم يكون `all` أو `humans` أو `bots`.", ephemeral=True)
            return
        await self._bulk(ctx, role, True, target)

    @commands.hybrid_command(
        name="unroleall",
        aliases=["سحب_رتبة_من_الكل"],
        description="سحب رتبة من كل الأعضاء (أو البشر/البوتات بس)",
    )
    @app_commands.describe(role="الرتبة", target="all / humans / bots")
    @commands.guild_only()
    @sensitive_check("administrator")
    @commands.bot_has_permissions(manage_roles=True)
    async def unroleall(
        self, ctx: commands.Context, role: discord.Role, target: Optional[str] = "all"
    ) -> None:
        target = (target or "all").lower()
        if target not in ("all", "humans", "bots"):
            await ctx.send("❌ الهدف لازم يكون `all` أو `humans` أو `bots`.", ephemeral=True)
            return
        await self._bulk(ctx, role, False, target)

    # ------------------------------------------------------------ create / delete / info
    @commands.hybrid_command(
        name="createrole",
        aliases=["انشاء_رتبة"],
        description="إنشاء رتبة جديدة",
    )
    @app_commands.describe(name="اسم الرتبة", color="اللون بصيغة hex مثل #7C3AED (اختياري)")
    @commands.guild_only()
    @sensitive_check("manage_roles")
    @commands.bot_has_permissions(manage_roles=True)
    async def createrole(self, ctx: commands.Context, name: str, color: Optional[str] = None) -> None:
        assert ctx.guild is not None
        colour = discord.Colour.default()
        if color:
            try:
                colour = discord.Colour.from_str(color if color.startswith("#") else f"#{color}")
            except ValueError:
                await ctx.send("❌ اللون غلط. اكتبه بصيغة hex زي `#7C3AED`.", ephemeral=True)
                return
        role = await ctx.guild.create_role(name=name[:100], colour=colour, reason=f"بواسطة {ctx.author}")
        await ctx.send(embed=discord.Embed(description=f"✅ تم إنشاء الرتبة {role.mention}", color=Colors.SUCCESS))

    @commands.hybrid_command(
        name="deleterole",
        aliases=["حذف_رتبة"],
        description="حذف رتبة",
    )
    @app_commands.describe(role="الرتبة")
    @commands.guild_only()
    @sensitive_check("manage_roles")
    @commands.bot_has_permissions(manage_roles=True)
    async def deleterole(self, ctx: commands.Context, *, role: discord.Role) -> None:
        if err := role_error(ctx, role):
            await ctx.send(f"❌ {err}", ephemeral=True)
            return
        name = role.name
        await role.delete(reason=f"بواسطة {ctx.author}")
        await ctx.send(embed=discord.Embed(description=f"🗑️ تم حذف الرتبة **{name}**", color=Colors.WARN))

    @commands.hybrid_command(
        name="roleinfo",
        aliases=["معلومات_رتبة"],
        description="معلومات عن رتبة",
    )
    @app_commands.describe(role="الرتبة")
    @commands.guild_only()
    async def roleinfo(self, ctx: commands.Context, *, role: discord.Role) -> None:
        embed = discord.Embed(title=f"🎭 {role.name}", color=role.color if role.color.value else Colors.MAIN)
        embed.add_field(name="🆔 ID", value=str(role.id))
        embed.add_field(name="👥 عدد الأعضاء", value=str(len(role.members)))
        embed.add_field(name="🎨 اللون", value=str(role.color))
        embed.add_field(name="📌 معروضة منفصلة", value="أيوه" if role.hoist else "لأ")
        embed.add_field(name="🔔 قابلة للمنشن", value="أيوه" if role.mentionable else "لأ")
        embed.add_field(name="📅 اتعملت", value=discord.utils.format_dt(role.created_at, "D"))
        await ctx.send(embed=embed)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Roles(bot))