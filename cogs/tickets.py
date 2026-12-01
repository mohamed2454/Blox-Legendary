from __future__ import annotations

import asyncio
import datetime as dt
import html
import io
import logging
import time
from typing import Literal, Optional

import discord
from discord import app_commands
from discord.ext import commands, tasks

from utils.helpers import BRAND, Colors, PREFIX, app_sensitive_check, asset_file, ts

log = logging.getLogger("legend.tickets")

# (الاسم، الإيموجي، الوصف) — عدّل القائمة دي زي ما تحب (لحد 5 أنواع لو هتستخدم الأزرار)
TICKET_TYPES = [
    ("اطلب بوت", "🤖", "طلب برمجة أو تجهيز بوت خاص للسيرفر"),
    ("الدعم الفني", "🛠️", "مشكلة تقنية أو محتاج مساعدة"),
    ("استفسار عام", "❓", "عندك سؤال أو استفسار"),
    ("شكوى / بلاغ", "🚨", "تبلغ عن عضو أو مشكلة"),
    ("شراكة وتعاون", "🤝", "عايز تعمل شراكة مع السيرفر"),
]

DEFAULT_WELCOME = (
    "أهلاً {user} 👋\n"
    "اشرح مشكلتك أو طلبك بالتفصيل وفريق الدعم هيرد عليك في أقرب وقت.\n"
    "🔒 لإغلاق التذكرة اضغط الزر تحت."
)

OPEN_PERMS = dict(view_channel=True, send_messages=True, attach_files=True, embed_links=True, read_message_history=True)


def is_staff(member: discord.Member, support_role_id: Optional[int]) -> bool:
    perms = member.guild_permissions
    if perms.administrator or perms.manage_channels:
        return True
    return bool(support_role_id) and any(r.id == support_role_id for r in member.roles)


def get_cog(bot: commands.Bot) -> "Tickets":
    return bot.get_cog("Tickets")  # type: ignore[return-value]


# ============================================================== Modals
class TicketModal(discord.ui.Modal):
    """نافذة بيملاها العضو قبل فتح التذكرة (زي Ticket Tool)."""

    def __init__(self, bot: commands.Bot, category_name: str):
        super().__init__(title=f"🎫 {category_name}"[:45])
        self.bot = bot
        self.category_name = category_name
        is_bot_order = category_name == "اطلب بوت"
        self.subject = discord.ui.TextInput(
            label="اسم / فكرة البوت" if is_bot_order else "موضوع التذكرة",
            placeholder="مثال: بوت إدارة وتذاكر متكامل" if is_bot_order else "اكتب موضوع تذكرتك باختصار",
            max_length=80,
            required=True,
        )
        self.details = discord.ui.TextInput(
            label="تفاصيل الطلب والمميزات" if is_bot_order else "التفاصيل",
            style=discord.TextStyle.paragraph,
            required=is_bot_order,
            max_length=1000,
            placeholder=(
                "اكتب كل المميزات والأوامر اللي محتاجها في البوت..."
                if is_bot_order
                else "اشرح مشكلتك أو طلبك (اختياري)"
            ),
        )
        self.add_item(self.subject)
        self.add_item(self.details)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await get_cog(self.bot).open_ticket(
            interaction, self.category_name, self.subject.value.strip(), self.details.value.strip()
        )

    async def on_error(self, interaction: discord.Interaction, error: Exception) -> None:
        log.error("خطأ في نافذة التذكرة", exc_info=error)
        try:
            if interaction.response.is_done():
                await interaction.followup.send("❌ حصل خطأ، جرب تاني.", ephemeral=True)
            else:
                await interaction.response.send_message("❌ حصل خطأ، جرب تاني.", ephemeral=True)
        except discord.HTTPException:
            pass


class CloseModal(discord.ui.Modal, title="🔒 إغلاق التذكرة"):
    reason = discord.ui.TextInput(
        label="سبب الإغلاق (اختياري)", required=False, max_length=200, placeholder="مثال: تم حل المشكلة"
    )

    def __init__(self, bot: commands.Bot):
        super().__init__()
        self.bot = bot

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        cog = get_cog(self.bot)
        channel = interaction.channel
        if not isinstance(channel, discord.TextChannel) or not isinstance(interaction.user, discord.Member):
            return
        ok, msg = await cog.close_checked(channel, interaction.user, self.reason.value.strip() or "بدون سبب")
        await interaction.followup.send(msg, ephemeral=True)


# ============================================================== Panel views
class OpenButton(discord.ui.Button):
    def __init__(self, bot: commands.Bot, idx: int):
        name, emoji, _ = TICKET_TYPES[idx]
        super().__init__(label=name, emoji=emoji, style=discord.ButtonStyle.primary, custom_id=f"ticket:open:{idx}")
        self.bot = bot
        self.idx = idx

    async def callback(self, interaction: discord.Interaction) -> None:
        cog = get_cog(self.bot)
        if problem := await cog.check_can_open(interaction):
            await interaction.response.send_message(problem, ephemeral=True)
            return
        await interaction.response.send_modal(TicketModal(self.bot, TICKET_TYPES[self.idx][0]))


class TicketButtonsPanel(discord.ui.View):
    def __init__(self, bot: commands.Bot):
        super().__init__(timeout=None)
        for i in range(min(len(TICKET_TYPES), 5)):
            self.add_item(OpenButton(bot, i))


class TicketSelect(discord.ui.Select):
    def __init__(self, bot: commands.Bot):
        super().__init__(
            placeholder="اختار نوع التذكرة 🎫",
            custom_id="ticket:open",
            min_values=1,
            max_values=1,
            options=[
                discord.SelectOption(label=name, emoji=emoji, description=desc, value=name)
                for name, emoji, desc in TICKET_TYPES
            ],
        )
        self.bot = bot

    async def callback(self, interaction: discord.Interaction) -> None:
        cog = get_cog(self.bot)
        if problem := await cog.check_can_open(interaction):
            await interaction.response.send_message(problem, ephemeral=True)
        else:
            await interaction.response.send_modal(TicketModal(self.bot, self.values[0]))
        try:
            if interaction.message:
                await interaction.message.edit(view=TicketSelectPanel(self.bot))
        except discord.HTTPException:
            pass


class TicketSelectPanel(discord.ui.View):
    def __init__(self, bot: commands.Bot):
        super().__init__(timeout=None)
        self.add_item(TicketSelect(bot))


# ============================================================== Control views
class TicketControlView(discord.ui.View):
    """الأزرار اللي جوه التذكرة المفتوحة: إغلاق + استلام."""

    def __init__(self, bot: commands.Bot, claimed: bool = False):
        super().__init__(timeout=None)
        self.bot = bot
        if claimed:
            self.claim.label = "تحرير التذكرة"
            self.claim.emoji = "🔓"
            self.claim.style = discord.ButtonStyle.secondary

    @discord.ui.button(label="إغلاق التذكرة", emoji="🔒", style=discord.ButtonStyle.danger, custom_id="ticket:close")
    async def close_btn(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        cog = get_cog(self.bot)
        row = await cog.get_ticket(interaction.channel_id or 0)
        assert isinstance(interaction.user, discord.Member)
        if not row:
            await interaction.response.send_message("❌ دي مش تذكرة نشطة.", ephemeral=True)
            return
        if not await cog.can_manage(interaction.user, row):
            await interaction.response.send_message("🚫 مش مسموحلك تقفل التذكرة دي.", ephemeral=True)
            return
        await interaction.response.send_modal(CloseModal(self.bot))

    @discord.ui.button(label="استلام التذكرة", emoji="🙋", style=discord.ButtonStyle.success, custom_id="ticket:claim")
    async def claim(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        cog = get_cog(self.bot)
        assert isinstance(interaction.user, discord.Member) and isinstance(interaction.channel, discord.TextChannel)
        ok, msg = await cog.toggle_claim(interaction.channel, interaction.user)
        if ok:
            await interaction.response.send_message(msg)
        else:
            await interaction.response.send_message(msg, ephemeral=True)


class ClosedControlView(discord.ui.View):
    """الأزرار اللي بتظهر بعد قفل التذكرة (زي Ticket Tool)."""

    def __init__(self, bot: commands.Bot):
        super().__init__(timeout=None)
        self.bot = bot

    async def _staff_row(self, interaction: discord.Interaction):
        cog = get_cog(self.bot)
        assert isinstance(interaction.user, discord.Member)
        row = await cog.get_ticket(interaction.channel_id or 0, closed=True)
        if not row:
            await interaction.response.send_message("❌ دي مش تذكرة.", ephemeral=True)
            return None
        if not is_staff(interaction.user, await cog.support_role_id(interaction.guild_id or 0)):
            await interaction.response.send_message("🚫 الزر ده لفريق الدعم بس.", ephemeral=True)
            return None
        return row

    @discord.ui.button(label="فتح التذكرة", emoji="🔓", style=discord.ButtonStyle.success, custom_id="ticket:reopen")
    async def reopen(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if not await self._staff_row(interaction):
            return
        assert isinstance(interaction.channel, discord.TextChannel) and isinstance(interaction.user, discord.Member)
        await interaction.response.defer()
        ok, msg = await get_cog(self.bot).reopen_ticket(interaction.channel, interaction.user)
        if ok:
            try:
                await interaction.message.edit(view=None)  # type: ignore[union-attr]
            except discord.HTTPException:
                pass
        await interaction.followup.send(msg, ephemeral=not ok)

    @discord.ui.button(label="السجل", emoji="📄", style=discord.ButtonStyle.secondary, custom_id="ticket:transcript")
    async def transcript(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        row = await self._staff_row(interaction)
        if not row or not isinstance(interaction.channel, discord.TextChannel):
            return
        await interaction.response.defer(ephemeral=True)
        data = await get_cog(self.bot).build_transcript(interaction.channel, row)
        await interaction.followup.send(
            file=discord.File(io.BytesIO(data), f"transcript-{row['id']:04d}.txt"), ephemeral=True
        )

    @discord.ui.button(label="حذف التذكرة", emoji="⛔", style=discord.ButtonStyle.danger, custom_id="ticket:delete")
    async def delete(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        row = await self._staff_row(interaction)
        if not row or not isinstance(interaction.channel, discord.TextChannel):
            return
        await interaction.response.send_message(
            embed=discord.Embed(description="⛔ هيتم حذف القناة بعد **5 ثواني**...", color=Colors.ERROR)
        )
        await get_cog(self.bot).delete_ticket(interaction.channel, interaction.user)


# ============================================================== Cog
class Tickets(commands.Cog):
    """نظام التذاكر على طريقة Ticket Tool / Wick: لوحة أزرار أو قائمة، نافذة بيانات، استلام، إغلاق بسبب، فتح من جديد، حذف، سجل HTML، وإغلاق تلقائي."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._closing: set[int] = set()

    async def cog_load(self) -> None:
        self.bot.add_view(TicketButtonsPanel(self.bot))
        self.bot.add_view(TicketSelectPanel(self.bot))
        self.bot.add_view(TicketControlView(self.bot))
        self.bot.add_view(ClosedControlView(self.bot))
        self.autoclose_loop.start()

    async def cog_unload(self) -> None:
        self.autoclose_loop.cancel()

    # ---------------------------------------------------------------- helpers
    async def get_ticket(self, channel_id: int, closed: bool = False):
        statuses = "('open','closed')" if closed else "('open')"
        return await self.bot.db.fetchone(
            f"SELECT * FROM tickets WHERE channel_id=? AND status IN {statuses}", (channel_id,)
        )

    async def support_role_id(self, guild_id: int) -> Optional[int]:
        return await self.bot.db.get_int(guild_id, "ticket_role")

    async def can_manage(self, member: discord.Member, row) -> bool:
        """صاحب التذكرة أو الدعم."""
        return member.id == row["user_id"] or is_staff(member, await self.support_role_id(member.guild.id))

    async def max_tickets(self, guild_id: int) -> int:
        return await self.bot.db.get_int(guild_id, "ticket_max") or 1

    async def check_can_open(self, interaction: discord.Interaction) -> Optional[str]:
        """يرجع رسالة منع لو العضو وصل للحد الأقصى، أو None لو يقدر يفتح."""
        guild = interaction.guild
        if guild is None:
            return "📍 التذاكر جوه السيرفرات بس."
        rows = await self.bot.db.fetchall(
            "SELECT id, channel_id FROM tickets WHERE guild_id=? AND user_id=? AND status='open'",
            (guild.id, interaction.user.id),
        )
        live = []
        for r in rows:
            if r["channel_id"] and guild.get_channel(r["channel_id"]):
                live.append(r)
            else:
                await self.bot.db.execute("UPDATE tickets SET status='deleted', closed_at=? WHERE id=?", (time.time(), r["id"]))
        limit = await self.max_tickets(guild.id)
        if len(live) >= limit:
            mentions = " ".join(f"<#{r['channel_id']}>" for r in live)
            return f"⚠️ وصلت للحد الأقصى من التذاكر المفتوحة (**{limit}**): {mentions}"
        return None

    def build_ticket_embed(self, guild: discord.Guild, row, owner: Optional[discord.abc.User], welcome: str) -> discord.Embed:
        mention = owner.mention if owner else f"<@{row['user_id']}>"
        embed = discord.Embed(
            title=f"🎫 تذكرة #{row['id']:04d} — {row['category'] or 'عام'}",
            description=welcome,
            color=Colors.SUCCESS if row["claimed_by"] else Colors.MAIN,
        )
        embed.add_field(name="👤 صاحب التذكرة", value=mention)
        embed.add_field(name="🗂️ النوع", value=row["category"] or "—")
        embed.add_field(name="🕒 فُتحت", value=ts(row["created_at"]))
        if row["subject"]:
            embed.add_field(name="📌 الموضوع", value=row["subject"][:1000], inline=False)
        embed.add_field(name="🙋 المسؤول", value=f"<@{row['claimed_by']}>" if row["claimed_by"] else "لسه محدش استلمها")
        embed.set_thumbnail(url="attachment://logo.png")
        embed.set_footer(text=f"{BRAND} • Ticket System")
        return embed

    async def refresh_panel(self, channel: discord.TextChannel, row) -> None:
        """يحدّث رسالة التحكم (المسؤول + شكل زر الاستلام)."""
        if not row["panel_message_id"]:
            return
        try:
            msg = await channel.fetch_message(row["panel_message_id"])
            owner = channel.guild.get_member(row["user_id"])
            welcome = msg.embeds[0].description if msg.embeds else DEFAULT_WELCOME
            embed = self.build_ticket_embed(channel.guild, row, owner, welcome or "")
            await msg.edit(embed=embed, view=TicketControlView(self.bot, claimed=bool(row["claimed_by"])))
        except discord.HTTPException:
            pass

    # ------------------------------------------------------------ open ticket
    async def open_ticket(self, interaction: discord.Interaction, category_name: str, subject: str, details: str) -> None:
        guild = interaction.guild
        user = interaction.user
        assert guild is not None and isinstance(user, discord.Member)
        db = self.bot.db
        await interaction.response.defer(ephemeral=True)

        if problem := await self.check_can_open(interaction):
            await interaction.followup.send(problem, ephemeral=True)
            return

        category_id = await db.get_int(guild.id, "ticket_category")
        category = guild.get_channel(category_id) if category_id else None
        if not isinstance(category, discord.CategoryChannel):
            category = None
        role_id = await self.support_role_id(guild.id)
        support_role = guild.get_role(role_id) if role_id else None

        overwrites: dict = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            user: discord.PermissionOverwrite(**OPEN_PERMS),
            guild.me: discord.PermissionOverwrite(
                view_channel=True, send_messages=True, manage_channels=True, manage_messages=True,
                embed_links=True, attach_files=True, read_message_history=True,
            ),
        }
        if support_role:
            overwrites[support_role] = discord.PermissionOverwrite(manage_messages=True, **OPEN_PERMS)

        ticket_id = await db.insert(
            "INSERT INTO tickets(guild_id, user_id, category, status, created_at, subject) VALUES(?,?,?,?,?,?)",
            (guild.id, user.id, category_name, "open", time.time(), subject or None),
        )
        try:
            channel = await guild.create_text_channel(
                name=f"ticket-{ticket_id:04d}",
                category=category,
                overwrites=overwrites,
                topic=f"تذكرة {user} | {category_name} | ID:{user.id}",
                reason=f"تذكرة جديدة من {user}",
            )
        except discord.HTTPException:
            await db.execute("DELETE FROM tickets WHERE id=?", (ticket_id,))
            await interaction.followup.send(
                "❌ معرفتش أعمل قناة التذكرة، تأكد إن البوت عنده صلاحية إدارة القنوات.", ephemeral=True
            )
            return

        template = await db.get_setting(guild.id, "ticket_welcome", DEFAULT_WELCOME) or DEFAULT_WELCOME
        welcome = template.replace("{user}", user.mention).replace("{server}", guild.name)
        row = await db.fetchone("SELECT * FROM tickets WHERE id=?", (ticket_id,))
        embed = self.build_ticket_embed(guild, row, user, welcome)
        mention = f"{user.mention} {support_role.mention}" if support_role else user.mention
        msg = await channel.send(
            content=mention,
            embed=embed,
            files=[asset_file("logo.png")],
            view=TicketControlView(self.bot),
            allowed_mentions=discord.AllowedMentions(users=True, roles=True),
        )
        await db.execute("UPDATE tickets SET channel_id=?, panel_message_id=? WHERE id=?", (channel.id, msg.id, ticket_id))
        if details:
            await channel.send(embed=discord.Embed(title="📝 التفاصيل", description=details, color=Colors.DARK))
        try:
            await msg.pin()
        except discord.HTTPException:
            pass
        await interaction.followup.send(f"✅ تم فتح تذكرتك: {channel.mention}", ephemeral=True)

    # ------------------------------------------------------------------ claim
    async def toggle_claim(self, channel: discord.TextChannel, user: discord.Member) -> tuple[bool, str]:
        row = await self.get_ticket(channel.id)
        if not row:
            return False, "❌ دي مش تذكرة نشطة."
        if not is_staff(user, await self.support_role_id(channel.guild.id)):
            return False, "🚫 الاستلام لفريق الدعم بس."
        if row["claimed_by"] and row["claimed_by"] != user.id:
            return False, f"⚠️ التذكرة دي متستلمة بالفعل بواسطة <@{row['claimed_by']}>."
        if row["claimed_by"] == user.id:
            await self.bot.db.execute("UPDATE tickets SET claimed_by=NULL WHERE id=?", (row["id"],))
            msg = f"🔓 {user.mention} حرّر التذكرة، أي حد من الدعم يقدر يستلمها."
        else:
            await self.bot.db.execute("UPDATE tickets SET claimed_by=? WHERE id=?", (user.id, row["id"]))
            msg = f"🙋 {user.mention} استلم التذكرة وهيساعدك دلوقتي."
        fresh = await self.get_ticket(channel.id)
        if fresh:
            await self.refresh_panel(channel, fresh)
        return True, msg

    # ------------------------------------------------------------------ close
    async def build_transcript(self, channel: discord.TextChannel, row) -> bytes:
        """سجل المحادثة كنص عادي مقروء (بيتعرض مباشرة في ديسكورد وعلى الموبايل)."""
        sep = "═" * 36
        out: list[str] = [
            sep,
            f"🎫 سجل التذكرة #{row['id']:04d} — {channel.guild.name}",
            f"القناة: #{channel.name}",
            "الأوقات بتوقيت UTC",
            sep,
            "",
        ]
        count = 0
        async for msg in channel.history(limit=None, oldest_first=True):
            count += 1
            stamp = msg.created_at.strftime("%Y-%m-%d %H:%M")
            out.append(f"[{stamp}] {msg.author.display_name}:")
            if msg.clean_content:
                out.extend(f"    {line}" for line in msg.clean_content.splitlines())
            for att in msg.attachments:
                out.append(f"    📎 مرفق: {att.filename} — {att.url}")
            for emb in msg.embeds:
                if emb.title:
                    out.append(f"    🧩 {emb.title}")
                if emb.description:
                    out.extend(f"       {line}" for line in emb.description.splitlines())
                for f in emb.fields:
                    out.append(f"       • {f.name}: {f.value}".replace("\n", " "))
            out.append("")
        out.extend([sep, f"عدد الرسائل: {count}", sep])
        return "\n".join(out).encode("utf-8")

    async def close_checked(self, channel: discord.TextChannel, closer: discord.Member, reason: str) -> tuple[bool, str]:
        """يتأكد من الصلاحية ويقفل التذكرة. يرجع (نجح؟، رسالة)."""
        row = await self.get_ticket(channel.id)
        if not row:
            return False, "❌ دي مش تذكرة نشطة."
        if not await self.can_manage(closer, row):
            return False, "🚫 مش مسموحلك تقفل التذكرة دي."
        await self.close_ticket(channel, closer, reason)
        return True, "✅ تم إغلاق التذكرة."

    async def close_ticket(self, channel: discord.TextChannel, closer: discord.abc.User, reason: str = "بدون سبب") -> None:
        if channel.id in self._closing:
            return
        self._closing.add(channel.id)
        try:
            db = self.bot.db
            row = await db.fetchone("SELECT * FROM tickets WHERE channel_id=? AND status='open'", (channel.id,))
            if not row:
                return
            await db.execute(
                "UPDATE tickets SET status='closed', closed_at=?, closed_by=?, close_reason=? WHERE id=?",
                (time.time(), closer.id, reason, row["id"]),
            )

            data = await self.build_transcript(channel, row)
            filename = f"transcript-{row['id']:04d}.txt"
            guild = channel.guild
            owner = guild.get_member(row["user_id"])

            embed = discord.Embed(title=f"🔒 تم إغلاق التذكرة #{row['id']:04d}", color=Colors.ERROR)
            embed.add_field(name="صاحبها", value=owner.mention if owner else f"<@{row['user_id']}>")
            embed.add_field(name="أغلقها", value=closer.mention)
            embed.add_field(name="النوع", value=row["category"] or "—")
            embed.add_field(name="فُتحت", value=ts(row["created_at"], "f"))
            if row["claimed_by"]:
                embed.add_field(name="المسؤول", value=f"<@{row['claimed_by']}>")
            if row["subject"]:
                embed.add_field(name="الموضوع", value=row["subject"][:500], inline=False)
            embed.add_field(name="السبب", value=reason[:500], inline=False)
            embed.set_footer(text=f"{BRAND} • Ticket System")

            log_id = await db.get_int(guild.id, "ticket_log")
            log_ch = guild.get_channel(log_id) if log_id else None
            if isinstance(log_ch, discord.TextChannel):
                try:
                    await log_ch.send(embed=embed, file=discord.File(io.BytesIO(data), filename))
                except discord.HTTPException:
                    log.warning("فشل إرسال السجل لروم اللوج")
            if owner:
                try:
                    await owner.send(
                        content=f"📄 ده سجل تذكرتك في **{guild.name}**",
                        embed=embed,
                        file=discord.File(io.BytesIO(data), filename),
                    )
                except discord.HTTPException:
                    pass

            overwrites = {
                target: ow for target, ow in channel.overwrites.items()
                if not (isinstance(target, discord.Member) and target.id != guild.me.id)
            }
            try:
                await channel.edit(name=f"closed-{row['id']:04d}", overwrites=overwrites, reason=f"إغلاق بواسطة {closer}")
            except discord.HTTPException:
                log.warning("مقدرتش أعدل صلاحيات/اسم القناة عند الإغلاق")

            closed = discord.Embed(
                title="🔒 التذكرة مقفولة",
                description=f"أغلقها {closer.mention}\n**السبب:** {reason}\n\nاستخدم الأزرار تحت لو عايز تفتحها تاني أو تحذفها.",
                color=Colors.ERROR,
            )
            await channel.send(embed=closed, view=ClosedControlView(self.bot))
            if row["panel_message_id"]:
                try:
                    orig = await channel.fetch_message(row["panel_message_id"])
                    await orig.edit(view=None)
                except discord.HTTPException:
                    pass
        finally:
            self._closing.discard(channel.id)

    async def reopen_ticket(self, channel: discord.TextChannel, user: discord.Member) -> tuple[bool, str]:
        db = self.bot.db
        row = await db.fetchone("SELECT * FROM tickets WHERE channel_id=? AND status='closed'", (channel.id,))
        if not row:
            return False, "❌ التذكرة دي مش مقفولة."
        if not is_staff(user, await self.support_role_id(channel.guild.id)):
            return False, "🚫 فتح التذكرة لفريق الدعم بس."
        owner = channel.guild.get_member(row["user_id"])
        if owner is None:
            return False, "⚠️ صاحب التذكرة خرج من السيرفر."
        overwrites = dict(channel.overwrites)
        overwrites[owner] = discord.PermissionOverwrite(**OPEN_PERMS)
        try:
            await channel.edit(name=f"ticket-{row['id']:04d}", overwrites=overwrites, reason=f"إعادة فتح بواسطة {user}")
        except discord.HTTPException:
            return False, "❌ معرفتش أعدل القناة، راجع صلاحياتي."
        await db.execute(
            "UPDATE tickets SET status='open', closed_at=NULL, closed_by=NULL, close_reason=NULL WHERE id=?", (row["id"],)
        )
        fresh = await db.fetchone("SELECT * FROM tickets WHERE id=?", (row["id"],))
        if fresh:
            await self.refresh_panel(channel, fresh)
        await channel.send(
            content=owner.mention,
            embed=discord.Embed(description=f"🔓 {user.mention} أعاد فتح التذكرة.", color=Colors.SUCCESS),
        )
        return True, "✅ تم فتح التذكرة من جديد."

    async def delete_ticket(self, channel: discord.TextChannel, user: discord.abc.User) -> None:
        await self.bot.db.execute(
            "UPDATE tickets SET status='deleted', closed_at=COALESCE(closed_at, ?) WHERE channel_id=?",
            (time.time(), channel.id),
        )
        await asyncio.sleep(5)
        try:
            await channel.delete(reason=f"حذف التذكرة بواسطة {user}")
        except discord.HTTPException:
            pass

    # ---------------------------------------------------------- background
    @tasks.loop(minutes=10)
    async def autoclose_loop(self) -> None:
        db = self.bot.db
        rows = await db.fetchall("SELECT * FROM tickets WHERE status='open' AND channel_id IS NOT NULL")
        now = discord.utils.utcnow()
        for row in rows:
            guild = self.bot.get_guild(row["guild_id"])
            if guild is None:
                continue
            hours = await db.get_int(guild.id, "ticket_autoclose") or 0
            if hours <= 0:
                continue
            channel = guild.get_channel(row["channel_id"])
            if not isinstance(channel, discord.TextChannel):
                continue
            if channel.last_message_id:
                last = discord.utils.snowflake_time(channel.last_message_id)
            else:
                last = dt.datetime.fromtimestamp(row["created_at"], tz=dt.timezone.utc)
            if (now - last).total_seconds() >= hours * 3600:
                try:
                    await self.close_ticket(channel, guild.me, f"إغلاق تلقائي لعدم النشاط ({hours} ساعة)")
                except Exception:
                    log.exception("فشل الإغلاق التلقائي للتذكرة %s", row["id"])

    @autoclose_loop.before_loop
    async def _before_autoclose(self) -> None:
        await self.bot.wait_until_ready()

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel: discord.abc.GuildChannel) -> None:
        await self.bot.db.execute(
            "UPDATE tickets SET status='deleted', closed_at=COALESCE(closed_at, ?) WHERE channel_id=? AND status!='deleted'",
            (time.time(), channel.id),
        )

    # ======================================================= إعداد اللوحة (سلاش)
    @app_commands.command(name="ticket-setup", description="إنشاء لوحة التذاكر في روم معين")
    @app_commands.describe(
        channel="الروم اللي هتتبعت فيه لوحة التذاكر",
        category="الكاتيجوري اللي هتتفتح فيها التذاكر",
        support_role="رتبة فريق الدعم",
        log_channel="روم سجلات التذاكر (transcripts)",
        style="شكل اللوحة: أزرار أو قائمة اختيار",
        description="نص مخصص للوحة (اختياري)",
    )
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.guild_only()
    @app_sensitive_check("manage_guild")
    @app_commands.checks.bot_has_permissions(manage_channels=True, manage_roles=True)
    async def ticket_setup(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel,
        category: Optional[discord.CategoryChannel] = None,
        support_role: Optional[discord.Role] = None,
        log_channel: Optional[discord.TextChannel] = None,
        style: Literal["buttons", "dropdown"] = "buttons",
        description: Optional[str] = None,
    ) -> None:
        assert interaction.guild is not None
        gid = interaction.guild.id
        db = self.bot.db
        await db.set_setting(gid, "ticket_category", category.id if category else None)
        await db.set_setting(gid, "ticket_role", support_role.id if support_role else None)
        await db.set_setting(gid, "ticket_log", log_channel.id if log_channel else None)

        types_text = "\n".join(f"{e} **{n}** — {d}" for n, e, d in TICKET_TYPES)
        body = description or "محتاج مساعدة أو عايز تطلب بوت؟ اضغط على النوع المناسب تحت وهيتفتحلك روم خاص مع فريق الدعم."
        embed = discord.Embed(
            title=f"🎫 مركز الدعم — {BRAND}",
            description=f"{body}\n\n{types_text}\n\n⚠️ بتقدر تفتح تذكرة جديدة بس لما تقفل اللي قبلها (حسب الحد المسموح).",
            color=Colors.MAIN,
        )
        embed.set_image(url="attachment://banner.png")
        embed.set_thumbnail(url="attachment://logo.png")
        embed.set_footer(text=f"{interaction.guild.name} • Ticket System")
        view = TicketButtonsPanel(self.bot) if style == "buttons" else TicketSelectPanel(self.bot)
        try:
            await channel.send(embed=embed, files=[asset_file("banner.png"), asset_file("logo.png")], view=view)
        except discord.HTTPException:
            await interaction.response.send_message(f"❌ معرفتش أبعت في {channel.mention}، راجع الصلاحيات.", ephemeral=True)
            return
        await interaction.response.send_message(
            f"✅ تم إنشاء لوحة التذاكر في {channel.mention}.\n"
            "💡 ظبط باقي الإعدادات بـ `/ticket-config` (الحد الأقصى للتذاكر، الإغلاق التلقائي، رسالة الترحيب).",
            ephemeral=True,
        )

    @app_commands.command(name="ticket-config", description="إعدادات التذاكر: الحد الأقصى، الإغلاق التلقائي، رسالة الترحيب")
    @app_commands.describe(
        max_tickets="أقصى عدد تذاكر مفتوحة للعضو الواحد",
        autoclose_hours="يقفل التذكرة تلقائياً بعد كام ساعة من غير نشاط (0 = إيقاف)",
        welcome_message="رسالة ترحيب داخل التذكرة، تقدر تستخدم {user} و{server}",
    )
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.guild_only()
    @app_sensitive_check("manage_guild")
    async def ticket_config(
        self,
        interaction: discord.Interaction,
        max_tickets: Optional[app_commands.Range[int, 1, 10]] = None,
        autoclose_hours: Optional[app_commands.Range[int, 0, 720]] = None,
        welcome_message: Optional[app_commands.Range[str, 1, 800]] = None,
    ) -> None:
        assert interaction.guild is not None
        gid = interaction.guild.id
        db = self.bot.db
        if max_tickets is not None:
            await db.set_setting(gid, "ticket_max", max_tickets)
        if autoclose_hours is not None:
            await db.set_setting(gid, "ticket_autoclose", autoclose_hours)
        if welcome_message is not None:
            await db.set_setting(gid, "ticket_welcome", welcome_message)

        hours = await db.get_int(gid, "ticket_autoclose") or 0
        embed = discord.Embed(title="⚙️ إعدادات التذاكر", color=Colors.MAIN)
        embed.add_field(name="الحد الأقصى للعضو", value=str(await self.max_tickets(gid)))
        embed.add_field(name="الإغلاق التلقائي", value=f"{hours} ساعة" if hours else "متوقف")
        embed.add_field(
            name="رسالة الترحيب", value=(await db.get_setting(gid, "ticket_welcome", DEFAULT_WELCOME) or "")[:500], inline=False
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)

    # ======================================================= أوامر داخل التذكرة
    @commands.hybrid_group(
        name="ticket", aliases=["تذكرة"], description="أوامر التذاكر", invoke_without_command=True
    )
    @commands.guild_only()
    async def ticket(self, ctx: commands.Context) -> None:
        await ctx.send(
            embed=discord.Embed(
                title="🎫 أوامر التذاكر",
                description=(
                    f"`{PREFIX}ticket add @user` — إضافة عضو\n"
                    f"`{PREFIX}ticket remove @user` — إزالة عضو\n"
                    f"`{PREFIX}ticket rename اسم` — تغيير اسم القناة\n"
                    f"`{PREFIX}ticket claim` / `unclaim` — استلام / تحرير\n"
                    f"`{PREFIX}ticket close [سبب]` — إغلاق\n"
                    f"`{PREFIX}ticket reopen` — إعادة فتح\n"
                    f"`{PREFIX}ticket delete` — حذف القناة\n"
                    f"`{PREFIX}ticket transcript` — سجل المحادثة\n"
                    f"`{PREFIX}ticket list` — التذاكر المفتوحة\n\n"
                    f"اختصارات: `{PREFIX}close` `{PREFIX}claim` `{PREFIX}add` `{PREFIX}remove` `{PREFIX}rename`"
                ),
                color=Colors.MAIN,
            )
        )

    async def _staff_ticket(self, ctx: commands.Context, closed: bool = False):
        """يتأكد إن الأمر في تذكرة والمستخدم من الدعم. يرجع (صف التذكرة، القناة) أو None."""
        assert ctx.guild is not None and isinstance(ctx.author, discord.Member)
        row = await self.get_ticket(ctx.channel.id, closed=closed)
        if not row or not isinstance(ctx.channel, discord.TextChannel):
            await ctx.send("❌ الأمر ده بيشتغل جوه التذاكر بس.", ephemeral=True)
            return None
        if not is_staff(ctx.author, await self.support_role_id(ctx.guild.id)):
            await ctx.send("🚫 الأمر ده لفريق الدعم بس.", ephemeral=True)
            return None
        return row, ctx.channel

    async def _do_add(self, ctx: commands.Context, user: discord.Member) -> None:
        got = await self._staff_ticket(ctx)
        if not got:
            return
        _, channel = got
        await channel.set_permissions(user, **OPEN_PERMS)
        await ctx.send(f"✅ تمت إضافة {user.mention} للتذكرة.")

    async def _do_remove(self, ctx: commands.Context, user: discord.Member) -> None:
        got = await self._staff_ticket(ctx)
        if not got:
            return
        row, channel = got
        if user.id == row["user_id"]:
            await ctx.send("⚠️ مينفعش تشيل صاحب التذكرة.", ephemeral=True)
            return
        await channel.set_permissions(user, overwrite=None)
        await ctx.send(f"✅ تمت إزالة {user.mention} من التذكرة.")

    async def _do_rename(self, ctx: commands.Context, name: str) -> None:
        got = await self._staff_ticket(ctx)
        if not got:
            return
        _, channel = got
        await ctx.defer()
        await channel.edit(name=name[:90])
        await ctx.send(f"✅ تم تغيير الاسم إلى **{name[:90]}**.")

    async def _do_close(self, ctx: commands.Context, reason: str) -> None:
        assert isinstance(ctx.author, discord.Member)
        if not isinstance(ctx.channel, discord.TextChannel):
            await ctx.send("❌ الأمر ده بيشتغل جوه التذاكر بس.", ephemeral=True)
            return
        await ctx.defer(ephemeral=True)
        ok, msg = await self.close_checked(ctx.channel, ctx.author, reason)
        if not ok or ctx.interaction is not None:
            await ctx.send(msg, ephemeral=True)

    async def _do_claim(self, ctx: commands.Context, release: bool = False) -> None:
        assert isinstance(ctx.author, discord.Member)
        if not isinstance(ctx.channel, discord.TextChannel):
            await ctx.send("❌ الأمر ده بيشتغل جوه التذاكر بس.", ephemeral=True)
            return
        row = await self.get_ticket(ctx.channel.id)
        if release and row and row["claimed_by"] != ctx.author.id:
            if row["claimed_by"] and ctx.author.guild_permissions.manage_channels:
                await self.bot.db.execute("UPDATE tickets SET claimed_by=NULL WHERE id=?", (row["id"],))
                fresh = await self.get_ticket(ctx.channel.id)
                if fresh:
                    await self.refresh_panel(ctx.channel, fresh)
                await ctx.send("🔓 تم تحرير التذكرة.")
                return
            await ctx.send("⚠️ إنت مش مستلم التذكرة دي.", ephemeral=True)
            return
        if not release and row and row["claimed_by"] == ctx.author.id:
            await ctx.send("⚠️ إنت مستلمها بالفعل. استخدم `unclaim` لو عايز تحررها.", ephemeral=True)
            return
        ok, msg = await self.toggle_claim(ctx.channel, ctx.author)
        await ctx.send(msg, ephemeral=not ok)

    async def _do_reopen(self, ctx: commands.Context) -> None:
        assert isinstance(ctx.author, discord.Member)
        if not isinstance(ctx.channel, discord.TextChannel):
            await ctx.send("❌ الأمر ده بيشتغل جوه التذاكر بس.", ephemeral=True)
            return
        await ctx.defer()
        ok, msg = await self.reopen_ticket(ctx.channel, ctx.author)
        if not ok or ctx.interaction is not None:
            await ctx.send(msg, ephemeral=True)

    # ---- سلاش + بريفكس: --ticket <sub>
    @ticket.command(name="add", description="إضافة عضو للتذكرة")
    @app_commands.describe(user="العضو")
    async def ticket_add(self, ctx: commands.Context, user: discord.Member) -> None:
        await self._do_add(ctx, user)

    @ticket.command(name="remove", description="إزالة عضو من التذكرة")
    @app_commands.describe(user="العضو")
    async def ticket_remove(self, ctx: commands.Context, user: discord.Member) -> None:
        await self._do_remove(ctx, user)

    @ticket.command(name="rename", description="تغيير اسم قناة التذكرة")
    @app_commands.describe(name="الاسم الجديد")
    async def ticket_rename(self, ctx: commands.Context, *, name: str) -> None:
        await self._do_rename(ctx, name)

    @ticket.command(name="close", description="إغلاق التذكرة الحالية")
    @app_commands.describe(reason="سبب الإغلاق (اختياري)")
    async def ticket_close(self, ctx: commands.Context, *, reason: str = "بدون سبب") -> None:
        await self._do_close(ctx, reason)

    @ticket.command(name="claim", description="استلام التذكرة")
    async def ticket_claim(self, ctx: commands.Context) -> None:
        await self._do_claim(ctx)

    @ticket.command(name="unclaim", description="تحرير التذكرة")
    async def ticket_unclaim(self, ctx: commands.Context) -> None:
        await self._do_claim(ctx, release=True)

    @ticket.command(name="reopen", description="إعادة فتح تذكرة مقفولة")
    async def ticket_reopen(self, ctx: commands.Context) -> None:
        await self._do_reopen(ctx)

    @ticket.command(name="delete", description="حذف قناة التذكرة")
    async def ticket_delete(self, ctx: commands.Context) -> None:
        got = await self._staff_ticket(ctx, closed=True)
        if not got:
            return
        _, channel = got
        await ctx.send(embed=discord.Embed(description="⛔ هيتم حذف القناة بعد **5 ثواني**...", color=Colors.ERROR))
        await self.delete_ticket(channel, ctx.author)

    @ticket.command(name="transcript", description="سجل محادثة التذكرة كملف")
    async def ticket_transcript(self, ctx: commands.Context) -> None:
        got = await self._staff_ticket(ctx, closed=True)
        if not got:
            return
        row, channel = got
        await ctx.defer(ephemeral=True)
        data = await self.build_transcript(channel, row)
        await ctx.send(file=discord.File(io.BytesIO(data), f"transcript-{row['id']:04d}.txt"), ephemeral=True)

    @ticket.command(name="list", description="عرض التذاكر المفتوحة")
    async def ticket_list(self, ctx: commands.Context) -> None:
        assert ctx.guild is not None and isinstance(ctx.author, discord.Member)
        if not is_staff(ctx.author, await self.support_role_id(ctx.guild.id)):
            await ctx.send("🚫 الأمر ده لفريق الدعم بس.", ephemeral=True)
            return
        rows = await self.bot.db.fetchall(
            "SELECT * FROM tickets WHERE guild_id=? AND status='open' ORDER BY created_at DESC LIMIT 25", (ctx.guild.id,)
        )
        if not rows:
            await ctx.send("✅ مفيش تذاكر مفتوحة دلوقتي.", ephemeral=True)
            return
        lines = []
        for r in rows:
            claimed = f" • 🙋 <@{r['claimed_by']}>" if r["claimed_by"] else ""
            lines.append(f"<#{r['channel_id']}> — <@{r['user_id']}> • {r['category'] or '—'}{claimed}")
        await ctx.send(
            embed=discord.Embed(title=f"🎫 التذاكر المفتوحة ({len(rows)})", description="\n".join(lines), color=Colors.MAIN),
            ephemeral=True,
            allowed_mentions=discord.AllowedMentions.none(),
        )

    # ---- اختصارات بريفكس فقط: --close / --claim / --add ...
    @commands.command(name="close", aliases=["اغلاق", "قفل_تذكرة"])
    @commands.guild_only()
    async def p_close(self, ctx: commands.Context, *, reason: str = "بدون سبب") -> None:
        if await self.get_ticket(ctx.channel.id):
            await self._do_close(ctx, reason)

    @commands.command(name="claim", aliases=["استلام"])
    @commands.guild_only()
    async def p_claim(self, ctx: commands.Context) -> None:
        if await self.get_ticket(ctx.channel.id):
            await self._do_claim(ctx)

    @commands.command(name="unclaim", aliases=["تحرير"])
    @commands.guild_only()
    async def p_unclaim(self, ctx: commands.Context) -> None:
        if await self.get_ticket(ctx.channel.id):
            await self._do_claim(ctx, release=True)

    @commands.command(name="reopen", aliases=["اعادة_فتح"])
    @commands.guild_only()
    async def p_reopen(self, ctx: commands.Context) -> None:
        if await self.get_ticket(ctx.channel.id, closed=True):
            await self._do_reopen(ctx)

    @commands.command(name="add", aliases=["اضافة"])
    @commands.guild_only()
    async def p_add(self, ctx: commands.Context, user: discord.Member) -> None:
        if await self.get_ticket(ctx.channel.id):
            await self._do_add(ctx, user)

    @commands.command(name="remove", aliases=["ازالة"])
    @commands.guild_only()
    async def p_remove(self, ctx: commands.Context, user: discord.Member) -> None:
        if await self.get_ticket(ctx.channel.id):
            await self._do_remove(ctx, user)

    @commands.command(name="rename", aliases=["تسمية"])
    @commands.guild_only()
    async def p_rename(self, ctx: commands.Context, *, name: str) -> None:
        if await self.get_ticket(ctx.channel.id):
            await self._do_rename(ctx, name)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Tickets(bot))