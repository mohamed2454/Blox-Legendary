from __future__ import annotations

import random
import time
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from utils.helpers import COIN, Colors, fmt_num, format_seconds

DAILY_REWARD = 500
WORK_COOLDOWN = 3600
DAILY_COOLDOWN = 86400

JOBS = [
    "اشتغلت مبرمج في شركة ناشئة",
    "وصّلت أوردرات دليفري",
    "صلّحت عربية الجيران",
    "ساعدت في متجر إلكتروني",
    "صممت لوجو لعميل",
    "علّمت طلبة دروس خصوصية",
    "اشتغلت قهوجي في كافيه",
    "عملت فيديو مونتاج لصاحبك",
]


class Economy(commands.Cog):
    """اقتصاد السيرفر: رصيد، مكافأة يومية، شغل، تحويل، ترتيب الأغنياء."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.hybrid_command(name="balance", aliases=["bal", "رصيد", "فلوس"], description="شوف رصيدك أو رصيد عضو تاني")
    @app_commands.describe(member="العضو (الافتراضي: إنت)")
    @commands.guild_only()
    async def balance(self, ctx: commands.Context, member: Optional[discord.Member] = None) -> None:
        assert ctx.guild is not None
        target = member or ctx.author
        bal = await self.bot.db.get_balance(ctx.guild.id, target.id)
        embed = discord.Embed(description=f"💰 رصيد {target.mention}: **{fmt_num(bal)}** {COIN}", color=Colors.GOLD)
        embed.set_thumbnail(url=target.display_avatar.url)
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="daily", aliases=["يومي", "مكافأة"], description="خد مكافأتك اليومية")
    @commands.guild_only()
    async def daily(self, ctx: commands.Context) -> None:
        assert ctx.guild is not None
        db = self.bot.db
        gid, uid = ctx.guild.id, ctx.author.id
        await db.add_balance(gid, uid, 0)  # يتأكد إن الصف موجود
        row = await db.fetchone("SELECT last_daily FROM economy WHERE guild_id=? AND user_id=?", (gid, uid))
        now = time.time()
        last = row["last_daily"] if row else 0
        if now - last < DAILY_COOLDOWN:
            remaining = int(DAILY_COOLDOWN - (now - last))
            await ctx.send(
                f"⏳ خدت مكافأتك النهاردة، ارجع بعد **{format_seconds(remaining)}**.", ephemeral=True
            )
            return
        await db.execute("UPDATE economy SET last_daily=? WHERE guild_id=? AND user_id=?", (now, gid, uid))
        bal = await db.add_balance(gid, uid, DAILY_REWARD)
        embed = discord.Embed(
            description=f"🎁 استلمت مكافأتك اليومية **{fmt_num(DAILY_REWARD)}** {COIN}\nرصيدك الآن: **{fmt_num(bal)}** {COIN}",
            color=Colors.SUCCESS,
        )
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="work", aliases=["شغل", "عمل"], description="اشتغل واكسب فلوس (كل ساعة)")
    @commands.guild_only()
    async def work(self, ctx: commands.Context) -> None:
        assert ctx.guild is not None
        db = self.bot.db
        gid, uid = ctx.guild.id, ctx.author.id
        await db.add_balance(gid, uid, 0)
        row = await db.fetchone("SELECT last_work FROM economy WHERE guild_id=? AND user_id=?", (gid, uid))
        now = time.time()
        last = row["last_work"] if row else 0
        if now - last < WORK_COOLDOWN:
            remaining = int(WORK_COOLDOWN - (now - last))
            await ctx.send(
                f"😮‍💨 تعبت! ارتاح **{format_seconds(remaining)}** وارجع.", ephemeral=True
            )
            return
        await db.execute("UPDATE economy SET last_work=? WHERE guild_id=? AND user_id=?", (now, gid, uid))
        earned = random.randint(80, 250)
        bal = await db.add_balance(gid, uid, earned)
        await ctx.send(embed=discord.Embed(
            description=f"💼 {random.choice(JOBS)} وكسبت **{fmt_num(earned)}** {COIN}\nرصيدك: **{fmt_num(bal)}** {COIN}",
            color=Colors.SUCCESS,
        ))

    @commands.hybrid_command(name="give", aliases=["pay", "تحويل"], description="حوّل فلوس لعضو تاني")
    @app_commands.describe(member="العضو", amount="المبلغ")
    @commands.guild_only()
    async def give(
        self, ctx: commands.Context, member: discord.Member, amount: commands.Range[int, 1, 10_000_000]
    ) -> None:
        assert ctx.guild is not None
        if member.bot or member.id == ctx.author.id:
            await ctx.send("❌ مينفعش تحول للبوتات أو لنفسك.", ephemeral=True)
            return
        db = self.bot.db
        if not await db.try_spend(ctx.guild.id, ctx.author.id, amount):
            await ctx.send("❌ رصيدك مش كفاية.", ephemeral=True)
            return
        await db.add_balance(ctx.guild.id, member.id, amount)
        await ctx.send(
            f"💸 {ctx.author.mention} حوّل **{fmt_num(amount)}** {COIN} إلى {member.mention}"
        )

    @commands.hybrid_command(name="richest", aliases=["الاغنياء", "توب_فلوس"], description="ترتيب أغنى أعضاء السيرفر")
    @commands.guild_only()
    async def richest(self, ctx: commands.Context) -> None:
        assert ctx.guild is not None
        rows = await self.bot.db.fetchall(
            "SELECT user_id, balance FROM economy WHERE guild_id=? AND balance>0 ORDER BY balance DESC LIMIT 10",
            (ctx.guild.id,),
        )
        if not rows:
            await ctx.send("لسه مفيش حد عنده فلوس 💤", ephemeral=True)
            return
        medals = ["🥇", "🥈", "🥉"]
        lines = []
        for i, r in enumerate(rows):
            lines.append(f"{medals[i] if i < 3 else f'**{i + 1}.**'} <@{r['user_id']}> — **{fmt_num(r['balance'])}** {COIN}")
        embed = discord.Embed(title="💎 أغنى الأعضاء", description="\n".join(lines), color=Colors.GOLD)
        await ctx.send(embed=embed)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Economy(bot))
