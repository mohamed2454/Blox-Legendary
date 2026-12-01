from __future__ import annotations

import asyncio
import logging
import time
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from utils.helpers import Colors, fmt_num, format_seconds, sensitive_check, ts

log = logging.getLogger("legend.invites")

DEFAULT_MIN_AGE_DAYS = 7        # حساب أصغر من كده = وهمي
DEFAULT_QUICK_LEAVE_HOURS = 24  # خرج قبل كده = وهمي
NEW_NO_AVATAR_DAYS = 30         # حساب بدون صورة وأصغر من كده = وهمي

# كاش الدعوات: {code: (uses, inviter_id, max_uses)}
InviteCache = dict[str, tuple[int, Optional[int], int]]


def _status_icon(fake: int, left_at: Optional[float]) -> str:
    if fake:
        return "❌"
    if left_at:
        return "🚪"
    return "✅"


class Invites(commands.Cog):
    """تتبع الدعوات: مين دخل، مين دعاه، وكشف الدعوات الوهمية."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.cache: dict[int, InviteCache] = {}
        self.vanity: dict[int, int] = {}
        self.locks: dict[int, asyncio.Lock] = {}
        self._warned: set[int] = set()

    # ------------------------------------------------------------ الكاش
    def _lock(self, guild_id: int) -> asyncio.Lock:
        return self.locks.setdefault(guild_id, asyncio.Lock())

    async def _fetch(self, guild: discord.Guild) -> Optional[InviteCache]:
        """يجيب كل دعوات السيرفر. يرجع None لو معنديش صلاحية."""
        try:
            invites = await guild.invites()
        except (discord.Forbidden, discord.HTTPException):
            return None
        return {
            i.code: (i.uses or 0, i.inviter.id if i.inviter else None, i.max_uses or 0)
            for i in invites
        }

    async def _fetch_vanity_uses(self, guild: discord.Guild) -> Optional[int]:
        if "VANITY_URL" not in guild.features:
            return None
        try:
            vanity = await guild.vanity_invite()
        except (discord.Forbidden, discord.HTTPException):
            return None
        return (vanity.uses or 0) if vanity else None

    async def _snapshot(self, guild: discord.Guild) -> None:
        async with self._lock(guild.id):
            data = await self._fetch(guild)
            if data is not None:
                self.cache[guild.id] = data
            uses = await self._fetch_vanity_uses(guild)
            if uses is not None:
                self.vanity[guild.id] = uses

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        for guild in self.bot.guilds:
            await self._snapshot(guild)

    @commands.Cog.listener()
    async def on_guild_join(self, guild: discord.Guild) -> None:
        await self._snapshot(guild)

    @commands.Cog.listener()
    async def on_guild_remove(self, guild: discord.Guild) -> None:
        self.cache.pop(guild.id, None)
        self.vanity.pop(guild.id, None)

    @commands.Cog.listener()
    async def on_invite_create(self, invite: discord.Invite) -> None:
        if invite.guild is None:
            return
        cache = self.cache.setdefault(invite.guild.id, {})
        cache[invite.code] = (
            invite.uses or 0,
            invite.inviter.id if invite.inviter else None,
            invite.max_uses or 0,
        )

    # ملحوظة: مبنمسحش الدعوة من الكاش عند حذفها، لأن الدعوة اللي بتخلص استخداماتها
    # بتتحذف لوحدها وساعتها لازم نعرف إنها كانت هي اللي دخّلت العضو.

    # ---------------------------------------------------------- تحديد الدعوة
    async def _resolve_invite(self, guild: discord.Guild) -> tuple[str, Optional[str], Optional[int]]:
        """يرجع (المصدر, الكود, الداعي): المصدر = invite / vanity / unknown."""
        async with self._lock(guild.id):
            old = self.cache.get(guild.id, {})
            new = await self._fetch(guild)
            if new is None:
                return "unknown", None, None

            # 1) دعوة زاد عدد استخداماتها
            best: Optional[tuple[int, str]] = None
            for code, (uses, _inviter, _mx) in new.items():
                delta = uses - old.get(code, (0, None, 0))[0]
                if delta > 0 and (best is None or delta > best[0]):
                    best = (delta, code)

            # 2) دعوة اتحذفت لأنها خلصت استخداماتها
            gone: Optional[str] = None
            if best is None:
                for code, (uses, _inviter, mx) in old.items():
                    if code not in new and mx and uses + 1 >= mx:
                        gone = code
                        break

            # 3) رابط السيرفر المخصص (vanity)
            vanity_used = False
            v_uses = await self._fetch_vanity_uses(guild)
            if v_uses is not None:
                if v_uses > self.vanity.get(guild.id, v_uses):
                    vanity_used = True
                self.vanity[guild.id] = v_uses

            self.cache[guild.id] = new

            if best is not None:
                code = best[1]
                return "invite", code, new[code][1]
            if gone is not None:
                return "invite", gone, old[gone][1]
            if vanity_used:
                return "vanity", None, None
            return "unknown", None, None

    # ------------------------------------------------------------ الوهمي
    async def _cfg_int(self, guild_id: int, key: str, default: int) -> int:
        value = await self.bot.db.get_int(guild_id, key)
        return value if value is not None else default

    async def _fake_reasons(self, member: discord.Member, rejoin: bool) -> list[str]:
        min_age = await self._cfg_int(member.guild.id, "inv_min_age_days", DEFAULT_MIN_AGE_DAYS)
        age_seconds = (discord.utils.utcnow() - member.created_at).total_seconds()
        age_days = age_seconds / 86400
        reasons: list[str] = []
        if age_days < min_age:
            reasons.append(f"حساب جديد (عمره {format_seconds(int(age_seconds))})")
        if rejoin:
            reasons.append("دخول مكرر (دخل السيرفر قبل كده)")
        if member.avatar is None and age_days < NEW_NO_AVATAR_DAYS:
            reasons.append("حساب جديد وبدون صورة شخصية")
        return reasons

    async def _inviter_stats(self, guild_id: int, inviter_id: int) -> dict[str, int]:
        row = await self.bot.db.fetchone(
            "SELECT COUNT(*) AS total, "
            "COALESCE(SUM(fake=1),0) AS fake, "
            "COALESCE(SUM(fake=0 AND left_at IS NOT NULL),0) AS gone, "
            "COALESCE(SUM(fake=0 AND left_at IS NULL),0) AS valid "
            "FROM invite_joins WHERE guild_id=? AND inviter_id=? AND source!='bot'",
            (guild_id, inviter_id),
        )
        if row is None:
            return {"total": 0, "fake": 0, "gone": 0, "valid": 0}
        return {k: int(row[k]) for k in ("total", "fake", "gone", "valid")}

    async def _log_channel(self, guild: discord.Guild) -> Optional[discord.TextChannel]:
        channel_id = await self.bot.db.get_int(guild.id, "invite_log_channel")
        channel = guild.get_channel(channel_id) if channel_id else None
        return channel if isinstance(channel, discord.TextChannel) else None

    # ------------------------------------------------------------ الأحداث
    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member) -> None:
        try:
            if member.bot:
                await self._handle_bot_join(member)
            else:
                await self._handle_member_join(member)
        except Exception:
            log.exception("فشل تتبع دخول %s", member.id)

    async def _handle_member_join(self, member: discord.Member) -> None:
        guild = member.guild
        db = self.bot.db
        source, code, inviter_id = await self._resolve_invite(guild)

        prior = await db.fetchone(
            "SELECT 1 FROM invite_joins WHERE guild_id=? AND user_id=? AND source!='bot' LIMIT 1",
            (guild.id, member.id),
        )
        reasons = await self._fake_reasons(member, rejoin=prior is not None)
        fake = 1 if reasons else 0

        await db.insert(
            "INSERT INTO invite_joins(guild_id, user_id, inviter_id, code, source, joined_at, "
            "account_created, fake, fake_reason) VALUES(?,?,?,?,?,?,?,?,?)",
            (
                guild.id, member.id, inviter_id, code, source, time.time(),
                member.created_at.timestamp(), fake, " • ".join(reasons) or None,
            ),
        )

        channel = await self._log_channel(guild)
        if channel is None:
            return

        embed = discord.Embed(
            title="📥 عضو جديد دخل السيرفر",
            color=Colors.ERROR if fake else Colors.SUCCESS,
            timestamp=discord.utils.utcnow(),
        )
        embed.set_thumbnail(url=member.display_avatar.url)
        embed.add_field(name="👤 الداخل", value=f"{member.mention}\n`{member.id}`", inline=True)
        embed.add_field(name="🗓️ عمر الحساب", value=ts(member.created_at.timestamp(), "R"), inline=True)

        if source == "invite" and inviter_id:
            stats = await self._inviter_stats(guild.id, inviter_id)
            embed.add_field(
                name="📨 اتدعى بواسطة",
                value=f"<@{inviter_id}>\nالكود: `{code}`",
                inline=True,
            )
            embed.add_field(
                name="📊 إحصائيات الداعي",
                value=(
                    f"✅ فعلي: **{stats['valid']}** • ❌ وهمي: **{stats['fake']}** • "
                    f"🚪 غادر: **{stats['gone']}** • الكل: **{stats['total']}**"
                ),
                inline=False,
            )
        elif source == "invite":
            embed.add_field(name="📨 اتدعى بواسطة", value=f"غير معروف\nالكود: `{code}`", inline=True)
        elif source == "vanity":
            embed.add_field(name="📨 اتدعى بواسطة", value="رابط السيرفر المخصص (Vanity URL)", inline=True)
        else:
            embed.add_field(
                name="📨 اتدعى بواسطة",
                value="مقدرتش أحدد (ممكن البوت ينقصه صلاحية **Manage Server**)",
                inline=True,
            )
            if guild.id not in self._warned and not guild.me.guild_permissions.manage_guild:
                self._warned.add(guild.id)

        if fake:
            embed.add_field(name="⚠️ دعوة وهمية مشتبه فيها", value="\n".join(f"• {r}" for r in reasons), inline=False)
        else:
            embed.add_field(name="الحالة", value="✅ دعوة سليمة", inline=False)

        try:
            await channel.send(embed=embed)
        except discord.HTTPException:
            pass

    async def _handle_bot_join(self, member: discord.Member) -> None:
        """بوت اتضاف للسيرفر: نعرف مين اللي ضافه من الـ Audit Log."""
        guild = member.guild
        adder_id: Optional[int] = None
        if guild.me.guild_permissions.view_audit_log:
            await asyncio.sleep(1.5)  # الـ audit log بيتأخر ثواني
            try:
                async for entry in guild.audit_logs(limit=10, action=discord.AuditLogAction.bot_add):
                    if entry.target is not None and entry.target.id == member.id:
                        adder_id = entry.user.id if entry.user else None
                        break
            except discord.HTTPException:
                pass

        await self.bot.db.insert(
            "INSERT INTO invite_joins(guild_id, user_id, inviter_id, code, source, joined_at, "
            "account_created, fake, fake_reason) VALUES(?,?,?,?,?,?,?,0,NULL)",
            (guild.id, member.id, adder_id, None, "bot", time.time(), member.created_at.timestamp()),
        )

        channel = await self._log_channel(guild)
        if channel is None:
            return
        embed = discord.Embed(title="🤖 تمت إضافة بوت", color=Colors.MAIN, timestamp=discord.utils.utcnow())
        embed.set_thumbnail(url=member.display_avatar.url)
        embed.add_field(name="البوت", value=f"{member.mention}\n`{member.id}`", inline=True)
        embed.add_field(
            name="أضافه",
            value=f"<@{adder_id}>" if adder_id else "غير معروف (محتاج صلاحية **View Audit Log**)",
            inline=True,
        )
        try:
            await channel.send(embed=embed)
        except discord.HTTPException:
            pass

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member) -> None:
        if member.bot:
            return
        guild = member.guild
        db = self.bot.db
        row = await db.fetchone(
            "SELECT id, inviter_id, joined_at, fake FROM invite_joins "
            "WHERE guild_id=? AND user_id=? AND source!='bot' AND left_at IS NULL "
            "ORDER BY joined_at DESC LIMIT 1",
            (guild.id, member.id),
        )
        if row is None:
            return

        now = time.time()
        stayed = now - float(row["joined_at"])
        limit_hours = await self._cfg_int(guild.id, "inv_quick_leave_hours", DEFAULT_QUICK_LEAVE_HOURS)
        became_fake = not row["fake"] and stayed < limit_hours * 3600

        if became_fake:
            reason = f"غادر بعد {format_seconds(int(stayed))} فقط"
            await db.execute(
                "UPDATE invite_joins SET left_at=?, fake=1, "
                "fake_reason=CASE WHEN fake_reason IS NULL THEN ? ELSE fake_reason || ' • ' || ? END "
                "WHERE id=?",
                (now, reason, reason, row["id"]),
            )
        else:
            await db.execute("UPDATE invite_joins SET left_at=? WHERE id=?", (now, row["id"]))

        channel = await self._log_channel(guild)
        if channel is None:
            return
        embed = discord.Embed(
            title="📤 عضو غادر السيرفر",
            color=Colors.ERROR if (became_fake or row["fake"]) else Colors.WARN,
            timestamp=discord.utils.utcnow(),
        )
        embed.set_thumbnail(url=member.display_avatar.url)
        embed.add_field(name="👤 العضو", value=f"{member.mention}\n`{member.id}`", inline=True)
        embed.add_field(name="⏱️ فضل في السيرفر", value=format_seconds(int(stayed)), inline=True)
        embed.add_field(
            name="📨 كان مدعو بواسطة",
            value=f"<@{row['inviter_id']}>" if row["inviter_id"] else "غير معروف",
            inline=True,
        )
        if became_fake:
            embed.add_field(name="⚠️ اتحسب وهمي", value=f"• غادر بسرعة ({format_seconds(int(stayed))})", inline=False)
        try:
            await channel.send(embed=embed)
        except discord.HTTPException:
            pass

    # ------------------------------------------------------------- الأوامر
    @commands.hybrid_command(name="invites", aliases=["دعوات", "دعواتي", "inv"], description="شوف عدد الأعضاء اللي دعاهم عضو")
    @app_commands.describe(member="العضو (الافتراضي: إنت)")
    @commands.guild_only()
    async def invites(self, ctx: commands.Context, member: Optional[discord.Member] = None) -> None:
        assert ctx.guild is not None
        target = member or ctx.author
        stats = await self._inviter_stats(ctx.guild.id, target.id)
        embed = discord.Embed(title=f"📨 دعوات {target.display_name}", color=Colors.MAIN)
        embed.set_thumbnail(url=target.display_avatar.url)
        embed.add_field(name="✅ فعلي", value=fmt_num(stats["valid"]), inline=True)
        embed.add_field(name="❌ وهمي", value=fmt_num(stats["fake"]), inline=True)
        embed.add_field(name="🚪 غادر", value=fmt_num(stats["gone"]), inline=True)
        embed.set_footer(text=f"إجمالي اللي دعاهم: {fmt_num(stats['total'])}")
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="inviter", aliases=["الداعي", "مين_دعاه", "whoinvited"], description="اعرف مين اللي دعا عضو للسيرفر")
    @app_commands.describe(member="العضو (الافتراضي: إنت)")
    @commands.guild_only()
    async def inviter(self, ctx: commands.Context, member: Optional[discord.Member] = None) -> None:
        assert ctx.guild is not None
        target = member or ctx.author
        row = await self.bot.db.fetchone(
            "SELECT * FROM invite_joins WHERE guild_id=? AND user_id=? ORDER BY joined_at DESC LIMIT 1",
            (ctx.guild.id, target.id),
        )
        if row is None:
            await ctx.send(
                f"❔ مفيش سجل لدخول {target.mention} (غالباً دخل قبل ما نظام التتبع يشتغل).",
                allowed_mentions=discord.AllowedMentions.none(),
            )
            return

        embed = discord.Embed(title=f"🔎 دخول {target.display_name}", color=Colors.ERROR if row["fake"] else Colors.MAIN)
        embed.set_thumbnail(url=target.display_avatar.url)
        if row["source"] == "bot":
            who = f"🤖 بوت أضافه: <@{row['inviter_id']}>" if row["inviter_id"] else "🤖 بوت (الشخص اللي ضافه غير معروف)"
        elif row["source"] == "vanity":
            who = "🔗 دخل من رابط السيرفر المخصص"
        elif row["inviter_id"]:
            who = f"<@{row['inviter_id']}>" + (f" (الكود `{row['code']}`)" if row["code"] else "")
        else:
            who = "غير معروف"
        embed.add_field(name="📨 اتدعى بواسطة", value=who, inline=False)
        embed.add_field(name="📅 تاريخ الدخول", value=ts(row["joined_at"], "F"), inline=True)
        embed.add_field(name="🗓️ عمر الحساب وقت الدخول", value=ts(row["account_created"], "R"), inline=True)
        if row["source"] != "bot":
            embed.add_field(
                name="الحالة",
                value="❌ وهمي مشتبه فيه" if row["fake"] else ("🚪 غادر" if row["left_at"] else "✅ سليم"),
                inline=True,
            )
        if row["fake_reason"]:
            embed.add_field(name="⚠️ السبب", value="\n".join(f"• {r}" for r in row["fake_reason"].split(" • ")), inline=False)
        await ctx.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())

    @commands.hybrid_command(name="invited", aliases=["المدعوين", "دعاهم"], description="قائمة بالأعضاء اللي دعاهم عضو وحالة كل واحد")
    @app_commands.describe(member="العضو (الافتراضي: إنت)")
    @commands.guild_only()
    async def invited(self, ctx: commands.Context, member: Optional[discord.Member] = None) -> None:
        assert ctx.guild is not None
        target = member or ctx.author
        rows = await self.bot.db.fetchall(
            "SELECT user_id, fake, left_at, fake_reason, source FROM invite_joins "
            "WHERE guild_id=? AND inviter_id=? AND source!='bot' ORDER BY joined_at DESC LIMIT 25",
            (ctx.guild.id, target.id),
        )
        if not rows:
            await ctx.send(f"📭 {target.mention} لسه ما دعاش حد.", allowed_mentions=discord.AllowedMentions.none())
            return
        lines = []
        for r in rows:
            line = f"{_status_icon(r['fake'], r['left_at'])} <@{r['user_id']}>"
            if r["fake_reason"]:
                line += f" — {r['fake_reason']}"
            lines.append(line)
        embed = discord.Embed(
            title=f"👥 المدعوين بواسطة {target.display_name}",
            description="\n".join(lines),
            color=Colors.MAIN,
        )
        embed.set_footer(text="✅ فعلي • ❌ وهمي • 🚪 غادر — بيظهر آخر 25 بس")
        await ctx.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())

    @commands.hybrid_command(name="invitetop", aliases=["توب_دعوات", "topinvites"], description="ترتيب أكتر الأعضاء دعوةً")
    @commands.guild_only()
    async def invitetop(self, ctx: commands.Context) -> None:
        assert ctx.guild is not None
        rows = await self.bot.db.fetchall(
            "SELECT inviter_id, COUNT(*) AS total, SUM(fake=1) AS fake, "
            "SUM(fake=0 AND left_at IS NULL) AS valid FROM invite_joins "
            "WHERE guild_id=? AND inviter_id IS NOT NULL AND source!='bot' "
            "GROUP BY inviter_id ORDER BY valid DESC, total DESC LIMIT 10",
            (ctx.guild.id,),
        )
        if not rows:
            await ctx.send("📭 مفيش بيانات دعوات لسه.")
            return
        medals = ["🥇", "🥈", "🥉"]
        lines = [
            f"{medals[i] if i < 3 else f'**{i + 1}.**'} <@{r['inviter_id']}> — "
            f"✅ **{int(r['valid'] or 0)}** • ❌ {int(r['fake'] or 0)} • الكل {int(r['total'])}"
            for i, r in enumerate(rows)
        ]
        embed = discord.Embed(title="🏆 أكتر الأعضاء دعوةً", description="\n".join(lines), color=Colors.GOLD)
        await ctx.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())

    @commands.hybrid_command(name="invitelog", aliases=["لوج_الدعوات"], description="تحديد روم سجل الدعوات (سيبه فاضي للإيقاف)")
    @app_commands.describe(channel="الروم اللي هتتسجل فيه الدخول والمغادرة ومين دعاهم")
    @app_commands.default_permissions(manage_guild=True)
    @commands.guild_only()
    @sensitive_check("manage_guild")
    async def invitelog(self, ctx: commands.Context, channel: Optional[discord.TextChannel] = None) -> None:
        assert ctx.guild is not None
        if channel is None:
            await self.bot.db.set_setting(ctx.guild.id, "invite_log_channel", None)
            await ctx.send("✅ تم إيقاف سجل الدعوات (التتبع لسه شغال في الخلفية).", ephemeral=True)
            return
        perms = channel.permissions_for(ctx.guild.me)
        if not (perms.send_messages and perms.embed_links):
            await ctx.send(f"⚠️ محتاج صلاحية **إرسال رسائل + تضمين روابط** في {channel.mention}.", ephemeral=True)
            return
        await self.bot.db.set_setting(ctx.guild.id, "invite_log_channel", channel.id)
        note = ""
        if not ctx.guild.me.guild_permissions.manage_guild:
            note = "\n⚠️ لازم تدّي البوت صلاحية **Manage Server** عشان يعرف مين دعا مين."
        await ctx.send(f"✅ سجل الدعوات هيتبعت في {channel.mention}.{note}", ephemeral=True)

    @commands.hybrid_command(name="invitecfg", aliases=["اعدادات_الدعوات"], description="ضبط حساسية كشف الدعوات الوهمية")
    @app_commands.describe(
        min_age_days="أصغر عمر حساب مقبول بالأيام (الافتراضي 7)",
        quick_leave_hours="لو العضو خرج قبل كام ساعة يتحسب وهمي (الافتراضي 24)",
    )
    @app_commands.default_permissions(manage_guild=True)
    @commands.guild_only()
    @sensitive_check("manage_guild")
    async def invitecfg(
        self,
        ctx: commands.Context,
        min_age_days: Optional[commands.Range[int, 0, 365]] = None,
        quick_leave_hours: Optional[commands.Range[int, 0, 720]] = None,
    ) -> None:
        assert ctx.guild is not None
        gid = ctx.guild.id
        if min_age_days is not None:
            await self.bot.db.set_setting(gid, "inv_min_age_days", min_age_days)
        if quick_leave_hours is not None:
            await self.bot.db.set_setting(gid, "inv_quick_leave_hours", quick_leave_hours)
        age = await self._cfg_int(gid, "inv_min_age_days", DEFAULT_MIN_AGE_DAYS)
        hours = await self._cfg_int(gid, "inv_quick_leave_hours", DEFAULT_QUICK_LEAVE_HOURS)
        embed = discord.Embed(title="⚙️ إعدادات كشف الدعوات الوهمية", color=Colors.MAIN)
        embed.description = (
            "الدعوة بتتحسب **وهمية** لو حصل واحد من دول:\n"
            f"• عمر الحساب أقل من **{age}** يوم\n"
            f"• العضو غادر خلال **{hours}** ساعة من دخوله\n"
            "• العضو دخل السيرفر قبل كده (دخول مكرر)\n"
            f"• الحساب بدون صورة شخصية وعمره أقل من {NEW_NO_AVATAR_DAYS} يوم\n\n"
            f"للتعديل: `{ctx.prefix}invitecfg <أيام_الحساب> <ساعات_المغادرة>`"
        )
        await ctx.send(embed=embed, ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Invites(bot))
