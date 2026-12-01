from __future__ import annotations

import itertools
import logging
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands, tasks

from utils.helpers import BRAND, PREFIX, Colors, app_sensitive_check, asset_file, format_seconds, ts

log = logging.getLogger("legend.utility")

NUMBER_EMOJIS = ["1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣"]

HELP_PAGES: dict[str, tuple[str, str, str]] = {
    "home": ("🏠", "الرئيسية", (
        f"أهلاً بيك في **{BRAND}**! 👋\n"
        "كل الأوامر الأساسية بتشتغل **بالبريفكس** `--` وكمان **بالسلاش** `/`.\n"
        f"مثال: `{PREFIX}rank` أو `/rank`\n\n"
        "اختار قسم من القائمة تحت عشان تشوف أوامره.\n"
        "💡 اكتب `خط` في أي روم (للإدارة) والبوت يمسح رسالتك ويبعت صورة الخط.\n"
        "⚙️ بعد ما تجهز كل حاجة استخدم `/config` تراجع الإعدادات."
    )),
    "welcome": ("👋", "الترحيب", (
        "`/welcome setup` — تفعيل الترحيب (بصورة السيرفر) + رتبة تلقائية + رسالة مخصصة\n"
        "`/welcome leave` — رسائل المغادرة\n"
        "`/welcome dm` — ترحيب في الخاص\n"
        "`/welcome test` — جرب الشكل عليك\n"
        "`/welcome disable` — إيقاف النظام\n\n"
        "المتغيرات: `{user}` `{name}` `{server}` `{count}`"
    )),
    "tickets": ("🎫", "التذاكر", (
        "**إعداد (سلاش):**\n"
        "`/ticket-setup` — لوحة التذاكر (أول زر **اطلب بوت** 🤖 + باقي الأقسام)\n"
        "`/ticket-config` — الحد الأقصى • الإغلاق التلقائي • رسالة الترحيب\n\n"
        "**جوه التذكرة:**\n"
        f"`{PREFIX}close [سبب]` • `{PREFIX}claim` • `{PREFIX}unclaim` • `{PREFIX}reopen`\n"
        f"`{PREFIX}add @عضو` • `{PREFIX}remove @عضو` • `{PREFIX}rename اسم`\n"
        f"`{PREFIX}ticket list` • `{PREFIX}ticket transcript` • `{PREFIX}ticket delete`\n\n"
        "العضو بيملا نافذة (موضوع + تفاصيل)، والتذكرة بعد الإغلاق بتفضل مقفولة بأزرار **فتح / سجل / حذف**."
    )),
    "roles": ("🎭", "الرتب", (
        f"`{PREFIX}addrole @عضو الرتبة` — إعطاء رتبة\n"
        f"`{PREFIX}removerole @عضو الرتبة` — سحب رتبة\n"
        f"`{PREFIX}roleall الرتبة [all/humans/bots]` — إعطاء للكل\n"
        f"`{PREFIX}unroleall الرتبة` — سحب من الكل\n"
        f"`{PREFIX}createrole الاسم [#لون]` • `{PREFIX}deleterole الرتبة` • `{PREFIX}roleinfo الرتبة`"
    )),
    "apply": ("📝", "التقديم", (
        "`/apply-setup` — لوحة التقديم + روم المراجعة + رتبة القبول\n"
        "`/apply-toggle` — فتح/قفل التقديم\n\n"
        "المتقدم بيملا نموذج، والإدارة بتقبل أو ترفض بزر وبيوصله إشعار في الخاص."
    )),
    "giveaway": ("🎉", "الجيف أواي", (
        "`/giveaway start` — بدء جيف أواي (مدة، فائزين، رتبة مطلوبة)\n"
        "`/giveaway end` — إنهاء فوري\n"
        "`/giveaway reroll` — سحب فائز جديد\n"
        "`/giveaway list` — الجيف أواي الشغالة"
    )),
    "games": ("🎮", "الألعاب", (
        "كل لعبة بتشتغل **بالبريفكس** و**بالسلاش**، واكتب `--games` تشوف القائمة كاملة:\n"
        f"`{PREFIX}rps` حجر ورقة مقص • `{PREFIX}tictactoe @عضو` إكس أو\n"
        f"`{PREFIX}trivia` مسابقة معلومات • `{PREFIX}guess` خمّن الرقم\n"
        f"`{PREFIX}slots 100` سلوتس • `{PREFIX}blackjack 100` بلاك جاك\n"
        f"`{PREFIX}coinflip وش 50` عملة • `{PREFIX}dice 6` زهرة • `{PREFIX}8ball سؤالك` الكرة السحرية\n"
        f"`{PREFIX}roulette` روليت • `{PREFIX}chairs` كراسي موسيقية • `{PREFIX}mafia` مافيا"
    )),
    "invites": ("📨", "الدعوات", (
        f"`{PREFIX}invites [@عضو]` — عدد دعواته (فعلي / وهمي / غادر)\n"
        f"`{PREFIX}inviter [@عضو]` — مين اللي دعاه ودخل بأنهي كود\n"
        f"`{PREFIX}invited [@عضو]` — قائمة اللي دعاهم وحالة كل واحد\n"
        f"`{PREFIX}invitetop` — أكتر الأعضاء دعوةً\n"
        f"`{PREFIX}invitelog #روم` — روم سجل الدخول والمغادرة (للإدارة)\n"
        f"`{PREFIX}invitecfg [أيام] [ساعات]` — ضبط كشف الدعوات الوهمية\n\n"
        "**الدعوة الوهمية** = حساب جديد • خرج بسرعة • دخول مكرر • بدون صورة وجديد.\n"
        "كمان البوت بيسجل مين اللي ضاف أي **بوت** للسيرفر.\n"
        "⚠️ محتاج صلاحية **Manage Server** (ولـ **View Audit Log** للبوتات)."
    )),
    "economy": ("💰", "الاقتصاد", (
        f"`{PREFIX}balance` الرصيد • `{PREFIX}daily` مكافأة يومية • `{PREFIX}work` شغل كل ساعة\n"
        f"`{PREFIX}give @عضو مبلغ` تحويل • `{PREFIX}richest` ترتيب الأغنياء\n\n"
        "الفلوس بتتستخدم في ألعاب الرهان (سلوتس، بلاك جاك، عملة)."
    )),
    "xcoin": ("💠", "عملة X", (
        f"`{PREFIX}xbal` رصيد X • `{PREFIX}xsend @عضو 2` (أو `{PREFIX}تحويل_اكس`) تحويل X لعضو\n"
        f"`{PREFIX}shop` المتجر • `{PREFIX}buy حماية 2` شراء • `{PREFIX}inventory` الشنطة • `{PREFIX}order 1` طلب منتج\n\n"
        "**أدوات الروليت:** 🛡️ حماية • 🦺 درع • 💖 إنعاش • 💣 قنبلة\n"
        f"**للمالك والرتب المحددة:** `{PREFIX}xmint 1000000 [@عضو]` اصدار X • `{PREFIX}خصم @عضو 5` خصم مباشر • "
        f"`{PREFIX}سحب @عضو 5` سحب بموافقة العضو\n"
        "**إعداد المتجر:** `/x-setup` `/product-add` `/product-remove`"
    )),
    "levels": ("📈", "المستويات", (
        f"`{PREFIX}rank [@عضو]` كارت المستوى • `{PREFIX}top` الترتيب\n"
        "`/levels setrole` / `removerole` / `roles` — رتب المستويات\n"
        "`/levels channel` — روم الإعلانات • `/levels toggle` • `/levels reset`"
    )),
    "moderation": ("🛡️", "الإدارة", (
        f"`{PREFIX}sensitive add/remove/list/clear` — تحديد رتب الأوامر الحساسة (لصاحب السيرفر)\n"
        f"`{PREFIX}kick` `{PREFIX}ban` `{PREFIX}unban` `{PREFIX}timeout` `{PREFIX}untimeout`\n"
        f"`{PREFIX}warn` `{PREFIX}warnings` `{PREFIX}clearwarns` (3 تحذيرات = ميوت ساعة)\n"
        f"`{PREFIX}purge 20` — مسح رسائل • `{PREFIX}slowmode 5`\n"
        f"🔒 `{PREFIX}lock [#روم]` • 🔓 `{PREFIX}unlock [#روم]`\n"
        f"🙈 `{PREFIX}hide` • 👁️ `{PREFIX}unhide` • `{PREFIX}lockall` • `{PREFIX}unlockall`\n"
        "`/modlog` — روم السجلات • `/automod invites` / `/automod spam` — حماية تلقائية\n"
        f"`{PREFIX}linemode` — مين يقدر يكتب `خط`"
    )),
    "tools": ("🧰", "أدوات", (
        f"`{PREFIX}serverinfo` `{PREFIX}userinfo` `{PREFIX}avatar` `{PREFIX}botinfo` `{PREFIX}ping`\n"
        "`/poll` — تصويت • `/suggest` — اقتراح\n"
        "`/suggest-channel` — روم الاقتراحات • `/config` — حالة الإعدادات"
    )),
}


class HelpSelect(discord.ui.Select):
    def __init__(self) -> None:
        super().__init__(
            placeholder="اختار قسم 📚",
            options=[
                discord.SelectOption(label=label, emoji=emoji, value=key)
                for key, (emoji, label, _) in HELP_PAGES.items()
            ],
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        emoji, label, text = HELP_PAGES[self.values[0]]
        embed = discord.Embed(title=f"{emoji} {label}", description=text, color=Colors.MAIN)
        await interaction.response.edit_message(embed=embed, view=self.view)


class HelpView(discord.ui.View):
    def __init__(self, user: discord.abc.User):
        super().__init__(timeout=180)
        self.user = user
        self.add_item(HelpSelect())

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user.id:
            await interaction.response.send_message(f"استخدم `{PREFIX}help` بنفسك 😉", ephemeral=True)
            return False
        return True


class Utility(commands.Cog):
    """أوامر مساعدة: help، معلومات، تصويت، اقتراحات، حالة الإعدادات، وحالة البوت المتغيرة."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._status_cycle = itertools.count()

    async def cog_load(self) -> None:
        self.rotate_presence.start()

    async def cog_unload(self) -> None:
        self.rotate_presence.cancel()

    @tasks.loop(minutes=2)
    async def rotate_presence(self) -> None:
        members = sum(g.member_count or 0 for g in self.bot.guilds)
        options = [
            discord.Activity(type=discord.ActivityType.watching, name=f"{len(self.bot.guilds)} سيرفر"),
            discord.Activity(type=discord.ActivityType.listening, name=f"{members:,} عضو"),
            discord.Game(name=f"{PREFIX}help • /help"),
        ]
        await self.bot.change_presence(activity=options[next(self._status_cycle) % len(options)])

    @rotate_presence.before_loop
    async def _before_presence(self) -> None:
        await self.bot.wait_until_ready()

    # --------------------------------------------------------------- commands
    @commands.hybrid_command(name="help", aliases=["مساعدة", "اوامر", "h"], description="قائمة أوامر البوت")
    async def help(self, ctx: commands.Context) -> None:
        emoji, label, text = HELP_PAGES["home"]
        embed = discord.Embed(title=f"{emoji} مركز المساعدة", description=text, color=Colors.MAIN)
        embed.set_thumbnail(url="attachment://logo.png")
        embed.set_image(url="attachment://banner.png")
        embed.set_footer(text=BRAND)
        await ctx.send(
            embed=embed, view=HelpView(ctx.author), files=[asset_file("logo.png"), asset_file("banner.png")], ephemeral=True
        )

    @commands.hybrid_command(name="ping", aliases=["بنج"], description="سرعة استجابة البوت")
    async def ping(self, ctx: commands.Context) -> None:
        await ctx.send(f"🏓 Pong! **{round(self.bot.latency * 1000)}ms**")

    @commands.hybrid_command(name="botinfo", aliases=["بوت"], description="معلومات عن البوت")
    async def botinfo(self, ctx: commands.Context) -> None:
        uptime = (discord.utils.utcnow() - self.bot.started_at).total_seconds()  # type: ignore[attr-defined]
        embed = discord.Embed(title=f"🤖 {BRAND}", color=Colors.MAIN)
        embed.add_field(name="السيرفرات", value=f"{len(self.bot.guilds):,}")
        embed.add_field(name="الأعضاء", value=f"{sum(g.member_count or 0 for g in self.bot.guilds):,}")
        embed.add_field(name="الأوامر", value=str(len(set(c.qualified_name for c in self.bot.walk_commands())) + len(self.bot.tree.get_commands())))
        embed.add_field(name="مدة التشغيل", value=format_seconds(int(uptime)))
        embed.add_field(name="البينج", value=f"{round(self.bot.latency * 1000)}ms")
        embed.add_field(name="discord.py", value=discord.__version__)
        embed.set_thumbnail(url="attachment://logo.png")
        await ctx.send(embed=embed, file=asset_file("logo.png"))

    @commands.hybrid_command(name="serverinfo", aliases=["سيرفر"], description="معلومات السيرفر")
    @commands.guild_only()
    async def serverinfo(self, ctx: commands.Context) -> None:
        g = ctx.guild
        assert g is not None
        humans = sum(1 for m in g.members if not m.bot)
        embed = discord.Embed(title=g.name, description=g.description or None, color=Colors.MAIN)
        embed.add_field(name="👑 المالك", value=f"<@{g.owner_id}>")
        embed.add_field(name="📅 تاريخ الإنشاء", value=ts(g.created_at.timestamp(), "D"))
        embed.add_field(name="👥 الأعضاء", value=f"{g.member_count:,} ({humans:,} بشر)")
        embed.add_field(name="💬 الرومات", value=f"{len(g.text_channels)} نصي • {len(g.voice_channels)} صوتي")
        embed.add_field(name="🎭 الرتب", value=str(len(g.roles)))
        embed.add_field(name="🚀 البوستس", value=f"{g.premium_subscription_count} (المستوى {g.premium_tier})")
        embed.set_footer(text=f"ID: {g.id}")
        if g.icon:
            embed.set_thumbnail(url=g.icon.url)
        if g.banner:
            embed.set_image(url=g.banner.url)
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="userinfo", aliases=["user", "معلومات", "عضو"], description="معلومات عن عضو")
    @app_commands.describe(member="العضو (الافتراضي: إنت)")
    @commands.guild_only()
    async def userinfo(self, ctx: commands.Context, member: Optional[discord.Member] = None) -> None:
        m = member or ctx.author
        assert isinstance(m, discord.Member) and ctx.guild is not None
        embed = discord.Embed(title=str(m), color=m.color if m.color.value else Colors.MAIN)
        embed.set_thumbnail(url=m.display_avatar.url)
        embed.add_field(name="🆔 ID", value=str(m.id))
        embed.add_field(name="📅 أنشأ الحساب", value=ts(m.created_at.timestamp(), "D"))
        if m.joined_at:
            embed.add_field(name="📥 دخل السيرفر", value=ts(m.joined_at.timestamp(), "D"))
        top = [r.mention for r in reversed(m.roles) if r != ctx.guild.default_role][:10]
        embed.add_field(name=f"🎭 الرتب ({len(m.roles) - 1})", value=" ".join(top) or "—", inline=False)
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="avatar", aliases=["av", "افتار", "صورة"], description="عرض صورة عضو بحجم كبير")
    @app_commands.describe(member="العضو (الافتراضي: إنت)")
    async def avatar(self, ctx: commands.Context, member: Optional[discord.Member] = None) -> None:
        target = member or ctx.author
        embed = discord.Embed(title=f"صورة {target.display_name}", color=Colors.MAIN)
        embed.set_image(url=target.display_avatar.with_size(1024).url)
        await ctx.send(embed=embed)

    @app_commands.command(name="poll", description="اعمل تصويت")
    @app_commands.describe(question="السؤال", options="الخيارات مفصولة بـ | مثال: آه | لأ | ممكن (من 2 لـ 9)")
    @app_commands.guild_only()
    async def poll(self, interaction: discord.Interaction, question: app_commands.Range[str, 3, 250], options: str) -> None:
        choices = [o.strip() for o in options.split("|") if o.strip()]
        if not 2 <= len(choices) <= 9:
            await interaction.response.send_message("❌ لازم تكتب من **2 لـ 9** خيارات مفصولة بـ `|`.", ephemeral=True)
            return
        desc = "\n".join(f"{NUMBER_EMOJIS[i]} {c}" for i, c in enumerate(choices))
        embed = discord.Embed(title=f"📊 {question}", description=desc, color=Colors.MAIN)
        embed.set_footer(text=f"تصويت من {interaction.user.display_name}", icon_url=interaction.user.display_avatar.url)
        await interaction.response.send_message(embed=embed)
        msg = await interaction.original_response()
        for i in range(len(choices)):
            try:
                await msg.add_reaction(NUMBER_EMOJIS[i])
            except discord.HTTPException:
                break

    @app_commands.command(name="suggest-channel", description="تحديد روم الاقتراحات (سيبه فاضي للإيقاف)")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.guild_only()
    @app_sensitive_check("manage_guild")
    async def suggest_channel(self, interaction: discord.Interaction, channel: Optional[discord.TextChannel] = None) -> None:
        assert interaction.guild is not None
        await self.bot.db.set_setting(interaction.guild.id, "suggest_channel", channel.id if channel else None)
        await interaction.response.send_message(
            f"✅ الاقتراحات هتتبعت في {channel.mention}." if channel else "✅ تم إيقاف الاقتراحات.", ephemeral=True
        )

    @app_commands.command(name="suggest", description="ابعت اقتراح للإدارة")
    @app_commands.describe(suggestion="اقتراحك")
    @app_commands.guild_only()
    @app_commands.checks.cooldown(1, 30)
    async def suggest(self, interaction: discord.Interaction, suggestion: app_commands.Range[str, 5, 1000]) -> None:
        assert interaction.guild is not None
        channel_id = await self.bot.db.get_int(interaction.guild.id, "suggest_channel")
        channel = interaction.guild.get_channel(channel_id) if channel_id else None
        if not isinstance(channel, discord.TextChannel):
            await interaction.response.send_message("❌ نظام الاقتراحات مش مفعّل في السيرفر.", ephemeral=True)
            return
        embed = discord.Embed(title="💡 اقتراح جديد", description=suggestion, color=Colors.GOLD, timestamp=discord.utils.utcnow())
        embed.set_author(name=interaction.user.display_name, icon_url=interaction.user.display_avatar.url)
        try:
            msg = await channel.send(embed=embed)
            await msg.add_reaction("✅")
            await msg.add_reaction("❌")
        except discord.HTTPException:
            await interaction.response.send_message("❌ معرفتش أبعت الاقتراح، راجع صلاحياتي.", ephemeral=True)
            return
        await interaction.response.send_message(f"✅ تم إرسال اقتراحك في {channel.mention}.", ephemeral=True)

    @app_commands.command(name="config", description="مراجعة حالة إعدادات البوت في السيرفر")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.guild_only()
    @app_sensitive_check("manage_guild")
    async def config(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        assert guild is not None
        db = self.bot.db

        async def ch(key: str) -> str:
            cid = await db.get_int(guild.id, key)
            return f"<#{cid}>" if cid and guild.get_channel(cid) else "❌ غير محدد"

        async def role(key: str) -> str:
            rid = await db.get_int(guild.id, key)
            return f"<@&{rid}>" if rid and guild.get_role(rid) else "❌ غير محدد"

        async def flag(key: str, default: str = "0") -> str:
            return "🟢 شغال" if await db.get_setting(guild.id, key, default) == "1" else "🔴 متوقف"

        s_ids = await db.get_sensitive_roles(guild.id)
        s_roles = [f"<@&{rid}>" for rid in s_ids if guild.get_role(rid)]

        embed = discord.Embed(title=f"⚙️ إعدادات {guild.name}", color=Colors.MAIN)
        embed.add_field(name="👋 الترحيب", value=f"الروم: {await ch('welcome_channel')}\nالرتبة: {await role('welcome_role')}\nالمغادرة: {await ch('leave_channel')}")
        embed.add_field(name="🎫 التذاكر", value=f"الكاتيجوري: {await ch('ticket_category')}\nالدعم: {await role('ticket_role')}\nاللوج: {await ch('ticket_log')}")
        embed.add_field(name="📝 التقديم", value=f"المراجعة: {await ch('app_review_channel')}\nرتبة القبول: {await role('app_role')}\nالحالة: {await flag('app_open', '1')}")
        embed.add_field(name="📈 المستويات", value=f"الحالة: {await flag('levels_enabled', '1')}\nالإعلانات: {await ch('level_channel')}")
        embed.add_field(name="🛡️ الإدارة", value=f"السجلات: {await ch('log_channel')}\nمنع الدعوات: {await flag('automod_invites')}\nمنع السبام: {await flag('automod_spam')}")
        embed.add_field(name="💡 الاقتراحات", value=await ch("suggest_channel"))
        embed.add_field(name="🔐 رتب الأوامر الحساسة", value=" ".join(s_roles) if s_roles else "صلاحيات ديسكورد الافتراضية", inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Utility(bot))