from __future__ import annotations

import logging
import re
import time
from collections import defaultdict, deque
from datetime import timedelta
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from utils.helpers import Colors, format_seconds, parse_duration, ts

log = logging.getLogger("legend.mod")

INVITE_RE = re.compile(r"(discord\.gg|discord(?:app)?\.com/invite)/[\w-]+", re.I)
SPAM_LIMIT = 6        # عدد الرسائل
SPAM_WINDOW = 5.0     # خلال كام ثانية
SPAM_TIMEOUT = 300    # مدة الميوت (ثواني)
AUTO_TIMEOUT_WARNS = 3


def hierarchy_error(ctx: commands.Context, target: discord.Member) -> Optional[str]:
    guild = ctx.guild
    user = ctx.author
    assert guild is not None and isinstance(user, discord.Member)
    if target.id == user.id:
        return "مينفعش تعمل كده على نفسك 😅"
    if target.id == guild.owner_id:
        return "مينفعش تعمل كده على صاحب السيرفر."
    if target.id == guild.me.id:
        return "مش هعمل كده في نفسي 😂"
    if user.id != guild.owner_id and target.top_role >= user.top_role:
        return "رتبة العضو ده أعلى منك أو زيك."
    if target.top_role >= guild.me.top_role:
        return "رتبة العضو ده أعلى من رتبة البوت. ارفع رتبة البوت الأول."
    return None


class Moderation(commands.Cog):
    """أدوات الإدارة: كيك، باند، ميوت، تحذيرات، مسح، قفل الرومات، وأوتو مود."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._spam: dict[tuple[int, int], deque] = defaultdict(lambda: deque(maxlen=SPAM_LIMIT))

    # ---------------------------------------------------------------- helpers
    async def log_action(self, guild: discord.Guild, embed: discord.Embed) -> None:
        channel_id = await self.bot.db.get_int(guild.id, "log_channel")
        channel = guild.get_channel(channel_id) if channel_id else None
        if isinstance(channel, discord.TextChannel):
            try:
                await channel.send(embed=embed)
            except discord.HTTPException:
                pass

    def action_embed(self, title: str, target: discord.abc.User, mod: discord.abc.User, reason: str, color: int, extra: str = "") -> discord.Embed:
        embed = discord.Embed(title=title, color=color, timestamp=discord.utils.utcnow())
        embed.add_field(name="العضو", value=f"{target.mention} (`{target.id}`)")
        embed.add_field(name="بواسطة", value=mod.mention)
        embed.add_field(name="السبب", value=reason, inline=False)
        if extra:
            embed.add_field(name="تفاصيل", value=extra, inline=False)
        embed.set_thumbnail(url=target.display_avatar.url)
        return embed

    async def dm(self, user: discord.abc.User, text: str, guild: discord.Guild, reason: str, color: int = Colors.ERROR) -> None:
        try:
            await user.send(embed=discord.Embed(
                title=f"{text} في {guild.name}", description=f"**السبب:** {reason}", color=color))
        except discord.HTTPException:
            pass

    # ------------------------------------------------------------- automod
    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.author.bot or not message.guild or not isinstance(message.author, discord.Member):
            return
        member = message.author
        if member.guild_permissions.manage_messages:
            return
        guild = message.guild
        db = self.bot.db

        if await db.get_setting(guild.id, "automod_invites", "0") == "1" and INVITE_RE.search(message.content):
            try:
                await message.delete()
                await message.channel.send(f"🚫 {member.mention} ممنوع نشر روابط الدعوات هنا.", delete_after=6)
            except discord.HTTPException:
                pass
            return

        if await db.get_setting(guild.id, "automod_spam", "0") == "1":
            bucket = self._spam[(guild.id, member.id)]
            now = time.monotonic()
            bucket.append(now)
            if len(bucket) == SPAM_LIMIT and now - bucket[0] <= SPAM_WINDOW:
                bucket.clear()
                try:
                    await member.timeout(timedelta(seconds=SPAM_TIMEOUT), reason="أوتو مود: سبام")
                    await message.channel.send(f"🔇 {member.mention} اتعمله ميوت {SPAM_TIMEOUT // 60} دقايق بسبب السبام.", delete_after=8)
                    embed = self.action_embed("🤖 أوتو مود — سبام", member, guild.me, "إرسال رسائل بسرعة كبيرة", Colors.WARN)
                    await self.log_action(guild, embed)
                except discord.HTTPException:
                    pass

    # ------------------------------------------------------------ commands
    @commands.hybrid_command(name="kick", aliases=["طرد"], description="طرد عضو من السيرفر")
    @app_commands.describe(member="العضو", reason="السبب")
    @commands.guild_only()
    @commands.has_permissions(kick_members=True)
    @commands.bot_has_permissions(kick_members=True)
    async def kick(self, ctx: commands.Context, member: discord.Member, *, reason: str = "بدون سبب") -> None:
        assert ctx.guild is not None
        if err := hierarchy_error(ctx, member):
            await ctx.send(f"❌ {err}", ephemeral=True)
            return
        await self.dm(member, "تم طردك", ctx.guild, reason)
        await member.kick(reason=f"{ctx.author}: {reason}")
        embed = self.action_embed("👢 طرد عضو", member, ctx.author, reason, Colors.WARN)
        await ctx.send(embed=embed)
        await self.log_action(ctx.guild, embed)

    @commands.hybrid_command(name="ban", aliases=["حظر", "باند"], description="حظر عضو من السيرفر")
    @app_commands.describe(member="العضو", reason="السبب")
    @commands.guild_only()
    @commands.has_permissions(ban_members=True)
    @commands.bot_has_permissions(ban_members=True)
    async def ban(self, ctx: commands.Context, member: discord.Member, *, reason: str = "بدون سبب") -> None:
        assert ctx.guild is not None
        if err := hierarchy_error(ctx, member):
            await ctx.send(f"❌ {err}", ephemeral=True)
            return
        await self.dm(member, "تم حظرك", ctx.guild, reason)
        await member.ban(reason=f"{ctx.author}: {reason}", delete_message_seconds=0)
        embed = self.action_embed("🔨 حظر عضو", member, ctx.author, reason, Colors.ERROR)
        await ctx.send(embed=embed)
        await self.log_action(ctx.guild, embed)

    @commands.hybrid_command(name="unban", aliases=["فك_الحظر"], description="فك الحظر عن مستخدم")
    @app_commands.describe(user_id="ID المستخدم", reason="السبب")
    @commands.guild_only()
    @commands.has_permissions(ban_members=True)
    @commands.bot_has_permissions(ban_members=True)
    async def unban(self, ctx: commands.Context, user_id: str, *, reason: str = "بدون سبب") -> None:
        assert ctx.guild is not None
        if not user_id.isdigit():
            await ctx.send("❌ اكتب ID صحيح (أرقام بس).", ephemeral=True)
            return
        try:
            user = await self.bot.fetch_user(int(user_id))
            await ctx.guild.unban(user, reason=f"{ctx.author}: {reason}")
        except discord.NotFound:
            await ctx.send("❌ المستخدم ده مش محظور أو مش موجود.", ephemeral=True)
            return
        embed = self.action_embed("✅ فك حظر", user, ctx.author, reason, Colors.SUCCESS)
        await ctx.send(embed=embed)
        await self.log_action(ctx.guild, embed)

    @commands.hybrid_command(name="timeout", aliases=["ميوت", "mute"], description="ميوت مؤقت لعضو")
    @app_commands.describe(member="العضو", duration="المدة: 10m أو 2h أو 1d (أقصى حاجة 28 يوم)", reason="السبب")
    @commands.guild_only()
    @commands.has_permissions(moderate_members=True)
    @commands.bot_has_permissions(moderate_members=True)
    async def timeout(self, ctx: commands.Context, member: discord.Member, duration: str, *, reason: str = "بدون سبب") -> None:
        assert ctx.guild is not None
        seconds = parse_duration(duration)
        if seconds is None or not (1 <= seconds <= 28 * 86400):
            await ctx.send("❌ المدة غلط. مثال: `10m` أو `2h` أو `1d` (أقصى حاجة 28 يوم).", ephemeral=True)
            return
        if err := hierarchy_error(ctx, member):
            await ctx.send(f"❌ {err}", ephemeral=True)
            return
        await member.timeout(timedelta(seconds=seconds), reason=f"{ctx.author}: {reason}")
        await self.dm(member, "تم عمل ميوت لك", ctx.guild, f"{reason}\nالمدة: {format_seconds(seconds)}", Colors.WARN)
        embed = self.action_embed("🔇 ميوت مؤقت", member, ctx.author, reason, Colors.WARN, f"المدة: {format_seconds(seconds)}")
        await ctx.send(embed=embed)
        await self.log_action(ctx.guild, embed)

    @commands.hybrid_command(name="untimeout", aliases=["فك_الميوت", "unmute"], description="فك الميوت عن عضو")
    @app_commands.describe(member="العضو")
    @commands.guild_only()
    @commands.has_permissions(moderate_members=True)
    @commands.bot_has_permissions(moderate_members=True)
    async def untimeout(self, ctx: commands.Context, member: discord.Member) -> None:
        assert ctx.guild is not None
        await member.timeout(None, reason=f"فك الميوت بواسطة {ctx.author}")
        embed = self.action_embed("🔊 فك ميوت", member, ctx.author, "فك الميوت", Colors.SUCCESS)
        await ctx.send(embed=embed)
        await self.log_action(ctx.guild, embed)

    @commands.hybrid_command(name="warn", aliases=["تحذير"], description="تحذير عضو")
    @app_commands.describe(member="العضو", reason="سبب التحذير")
    @commands.guild_only()
    @commands.has_permissions(moderate_members=True)
    async def warn(self, ctx: commands.Context, member: discord.Member, *, reason: str) -> None:
        assert ctx.guild is not None
        if member.bot:
            await ctx.send("❌ مينفعش تحذر بوت.", ephemeral=True)
            return
        if err := hierarchy_error(ctx, member):
            await ctx.send(f"❌ {err}", ephemeral=True)
            return
        db = self.bot.db
        await db.insert(
            "INSERT INTO warnings(guild_id, user_id, mod_id, reason, created_at) VALUES(?,?,?,?,?)",
            (ctx.guild.id, member.id, ctx.author.id, reason, time.time()),
        )
        row = await db.fetchone(
            "SELECT COUNT(*) AS c FROM warnings WHERE guild_id=? AND user_id=?", (ctx.guild.id, member.id)
        )
        count = int(row["c"]) if row else 1
        extra = f"إجمالي التحذيرات: **{count}**"
        if count >= AUTO_TIMEOUT_WARNS and count % AUTO_TIMEOUT_WARNS == 0:
            try:
                await member.timeout(timedelta(hours=1), reason=f"وصل لـ {count} تحذيرات")
                extra += "\n🔇 تم عمل ميوت ساعة تلقائياً."
            except discord.HTTPException:
                pass
        await self.dm(member, "تم تحذيرك", ctx.guild, reason, Colors.WARN)
        embed = self.action_embed("⚠️ تحذير", member, ctx.author, reason, Colors.WARN, extra)
        await ctx.send(embed=embed)
        await self.log_action(ctx.guild, embed)

    @commands.hybrid_command(name="warnings", aliases=["تحذيرات", "warns"], description="عرض تحذيرات عضو")
    @app_commands.describe(member="العضو")
    @commands.guild_only()
    @commands.has_permissions(moderate_members=True)
    async def warnings(self, ctx: commands.Context, member: discord.Member) -> None:
        assert ctx.guild is not None
        rows = await self.bot.db.fetchall(
            "SELECT * FROM warnings WHERE guild_id=? AND user_id=? ORDER BY created_at DESC LIMIT 10",
            (ctx.guild.id, member.id),
        )
        if not rows:
            await ctx.send(f"✅ {member.mention} سجله نضيف، مفيش تحذيرات.", ephemeral=True)
            return
        lines = [f"**#{r['id']}** • {ts(r['created_at'], 'd')} • من <@{r['mod_id']}>\n└ {r['reason']}" for r in rows]
        embed = discord.Embed(title=f"⚠️ تحذيرات {member.display_name}", description="\n".join(lines), color=Colors.WARN)
        await ctx.send(embed=embed, ephemeral=True)

    @commands.hybrid_command(name="clearwarns", aliases=["مسح_التحذيرات"], description="مسح كل تحذيرات عضو")
    @app_commands.describe(member="العضو")
    @commands.guild_only()
    @commands.has_permissions(administrator=True)
    async def clearwarns(self, ctx: commands.Context, member: discord.Member) -> None:
        assert ctx.guild is not None
        n = await self.bot.db.execute("DELETE FROM warnings WHERE guild_id=? AND user_id=?", (ctx.guild.id, member.id))
        await ctx.send(f"✅ تم مسح **{n}** تحذير من {member.mention}.", ephemeral=True)

    @commands.hybrid_command(name="purge", aliases=["clear", "مسح"], description="مسح عدد من الرسائل")
    @app_commands.describe(amount="العدد (1-100)", member="مسح رسائل عضو معين فقط (اختياري)")
    @commands.guild_only()
    @commands.has_permissions(manage_messages=True)
    @commands.bot_has_permissions(manage_messages=True, read_message_history=True)
    async def purge(
        self, ctx: commands.Context, amount: commands.Range[int, 1, 100], member: Optional[discord.Member] = None
    ) -> None:
        channel = ctx.channel
        if not isinstance(channel, (discord.TextChannel, discord.Thread)):
            await ctx.send("❌ الأمر ده للرومات النصية بس.", ephemeral=True)
            return
        await ctx.defer(ephemeral=True)

        async def do_purge() -> list[discord.Message]:
            if member is not None:
                return await channel.purge(limit=amount, check=lambda m: m.author.id == member.id)
            return await channel.purge(limit=amount)

        if ctx.interaction is None:
            # في أوامر البريفكس: امسح رسالة الأمر نفسها الأول عشان ما تتحسبش
            try:
                await ctx.message.delete()
            except discord.HTTPException:
                pass
            deleted = await do_purge()
            await channel.send(f"🧹 تم مسح **{len(deleted)}** رسالة.", delete_after=4)
        else:
            deleted = await do_purge()
            await ctx.send(f"🧹 تم مسح **{len(deleted)}** رسالة.", ephemeral=True)

    # ------------------------------------------------------- قفل وفتح الرومات
    @commands.hybrid_command(name="lock", aliases=["قفل", "اقفل"], description="قفل روم (منع الأعضاء من الكتابة)")
    @app_commands.describe(channel="الروم (الافتراضي: الروم الحالي)")
    @commands.guild_only()
    @commands.has_permissions(manage_channels=True)
    @commands.bot_has_permissions(manage_channels=True)
    async def lock(self, ctx: commands.Context, channel: Optional[discord.TextChannel] = None) -> None:
        assert ctx.guild is not None
        target = channel or ctx.channel
        if not isinstance(target, discord.TextChannel):
            await ctx.send("❌ اختار روم نصي.", ephemeral=True)
            return
        overwrite = target.overwrites_for(ctx.guild.default_role)
        overwrite.send_messages = False
        await target.set_permissions(ctx.guild.default_role, overwrite=overwrite, reason=f"قفل بواسطة {ctx.author}")
        await ctx.send(embed=discord.Embed(description=f"🔒 تم قفل {target.mention}", color=Colors.ERROR))

    @commands.hybrid_command(name="unlock", aliases=["فتح", "افتح"], description="فتح روم")
    @app_commands.describe(channel="الروم (الافتراضي: الروم الحالي)")
    @commands.guild_only()
    @commands.has_permissions(manage_channels=True)
    @commands.bot_has_permissions(manage_channels=True)
    async def unlock(self, ctx: commands.Context, channel: Optional[discord.TextChannel] = None) -> None:
        assert ctx.guild is not None
        target = channel or ctx.channel
        if not isinstance(target, discord.TextChannel):
            await ctx.send("❌ اختار روم نصي.", ephemeral=True)
            return
        overwrite = target.overwrites_for(ctx.guild.default_role)
        overwrite.send_messages = None
        await target.set_permissions(ctx.guild.default_role, overwrite=overwrite, reason=f"فتح بواسطة {ctx.author}")
        await ctx.send(embed=discord.Embed(description=f"🔓 تم فتح {target.mention}", color=Colors.SUCCESS))

    @commands.hybrid_command(name="hide", aliases=["اخفاء", "اخفي"], description="إخفاء روم عن الأعضاء")
    @app_commands.describe(channel="الروم (الافتراضي: الروم الحالي)")
    @commands.guild_only()
    @commands.has_permissions(manage_channels=True)
    @commands.bot_has_permissions(manage_channels=True)
    async def hide(self, ctx: commands.Context, channel: Optional[discord.TextChannel] = None) -> None:
        assert ctx.guild is not None
        target = channel or ctx.channel
        if not isinstance(target, discord.TextChannel):
            await ctx.send("❌ اختار روم نصي.", ephemeral=True)
            return
        overwrite = target.overwrites_for(ctx.guild.default_role)
        overwrite.view_channel = False
        await target.set_permissions(ctx.guild.default_role, overwrite=overwrite, reason=f"إخفاء بواسطة {ctx.author}")
        await ctx.send(embed=discord.Embed(description=f"🙈 تم إخفاء **{target.name}** عن الأعضاء", color=Colors.WARN))

    @commands.hybrid_command(name="unhide", aliases=["اظهار", "اظهر"], description="إظهار روم كان مخفي")
    @app_commands.describe(channel="الروم (الافتراضي: الروم الحالي)")
    @commands.guild_only()
    @commands.has_permissions(manage_channels=True)
    @commands.bot_has_permissions(manage_channels=True)
    async def unhide(self, ctx: commands.Context, channel: Optional[discord.TextChannel] = None) -> None:
        assert ctx.guild is not None
        target = channel or ctx.channel
        if not isinstance(target, discord.TextChannel):
            await ctx.send("❌ اختار روم نصي.", ephemeral=True)
            return
        overwrite = target.overwrites_for(ctx.guild.default_role)
        overwrite.view_channel = None
        await target.set_permissions(ctx.guild.default_role, overwrite=overwrite, reason=f"إظهار بواسطة {ctx.author}")
        await ctx.send(embed=discord.Embed(description=f"👁️ تم إظهار {target.mention} للأعضاء", color=Colors.SUCCESS))

    @commands.hybrid_command(name="lockall", aliases=["قفل_الكل"], description="قفل كل الرومات النصية في السيرفر")
    @commands.guild_only()
    @commands.has_permissions(administrator=True)
    @commands.bot_has_permissions(manage_channels=True)
    async def lockall(self, ctx: commands.Context) -> None:
        await self._set_all(ctx, lock=True)

    @commands.hybrid_command(name="unlockall", aliases=["فتح_الكل"], description="فتح كل الرومات النصية في السيرفر")
    @commands.guild_only()
    @commands.has_permissions(administrator=True)
    @commands.bot_has_permissions(manage_channels=True)
    async def unlockall(self, ctx: commands.Context) -> None:
        await self._set_all(ctx, lock=False)

    async def _set_all(self, ctx: commands.Context, lock: bool) -> None:
        assert ctx.guild is not None
        await ctx.defer()
        changed = 0
        for ch in ctx.guild.text_channels:
            try:
                ow = ch.overwrites_for(ctx.guild.default_role)
                ow.send_messages = False if lock else None
                await ch.set_permissions(ctx.guild.default_role, overwrite=ow, reason=f"{'قفل' if lock else 'فتح'} الكل بواسطة {ctx.author}")
                changed += 1
            except discord.HTTPException:
                continue
        icon, word = ("🔒", "قفل") if lock else ("🔓", "فتح")
        await ctx.send(embed=discord.Embed(
            description=f"{icon} تم {word} **{changed}** روم.", color=Colors.ERROR if lock else Colors.SUCCESS))

    @commands.hybrid_command(name="slowmode", aliases=["بطيء"], description="تحديد الوضع البطيء للروم")
    @app_commands.describe(seconds="عدد الثواني (0 للإيقاف)")
    @commands.guild_only()
    @commands.has_permissions(manage_channels=True)
    @commands.bot_has_permissions(manage_channels=True)
    async def slowmode(self, ctx: commands.Context, seconds: commands.Range[int, 0, 21600]) -> None:
        if not isinstance(ctx.channel, discord.TextChannel):
            await ctx.send("❌ الأمر ده للرومات النصية بس.", ephemeral=True)
            return
        await ctx.channel.edit(slowmode_delay=seconds)
        await ctx.send("✅ تم إيقاف الوضع البطيء." if seconds == 0 else f"🐢 الوضع البطيء: **{seconds}** ثانية.")

    @app_commands.command(name="modlog", description="تحديد روم سجلات الإدارة (سيبه فاضي للإيقاف)")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.guild_only()
    @app_commands.checks.has_permissions(manage_guild=True)
    async def modlog(self, interaction: discord.Interaction, channel: Optional[discord.TextChannel] = None) -> None:
        assert interaction.guild is not None
        await self.bot.db.set_setting(interaction.guild.id, "log_channel", channel.id if channel else None)
        await interaction.response.send_message(
            f"✅ سجلات الإدارة في {channel.mention}." if channel else "✅ تم إيقاف سجلات الإدارة.", ephemeral=True
        )

    automod = app_commands.Group(
        name="automod",
        description="الحماية التلقائية",
        guild_only=True,
        default_permissions=discord.Permissions(manage_guild=True),
    )

    @automod.command(name="invites", description="حذف روابط دعوات ديسكورد تلقائياً")
    async def automod_invites(self, interaction: discord.Interaction, enabled: bool) -> None:
        assert interaction.guild is not None
        await self.bot.db.set_setting(interaction.guild.id, "automod_invites", "1" if enabled else "0")
        await interaction.response.send_message(
            "🛡️ حذف روابط الدعوات: " + ("**شغال**" if enabled else "**متوقف**") + " (الأعضاء اللي عندهم إدارة رسائل مستثنين).",
            ephemeral=True,
        )

    @automod.command(name="spam", description="ميوت تلقائي لمن يرسل رسائل بسرعة")
    async def automod_spam(self, interaction: discord.Interaction, enabled: bool) -> None:
        assert interaction.guild is not None
        await self.bot.db.set_setting(interaction.guild.id, "automod_spam", "1" if enabled else "0")
        await interaction.response.send_message(
            "🛡️ منع السبام: " + ("**شغال**" if enabled else "**متوقف**")
            + f" ({SPAM_LIMIT} رسائل في {int(SPAM_WINDOW)} ثواني = ميوت {SPAM_TIMEOUT // 60} دقايق).",
            ephemeral=True,
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Moderation(bot))