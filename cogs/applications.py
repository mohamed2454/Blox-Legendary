from __future__ import annotations

import json
import logging
import time
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from utils.helpers import Colors, app_sensitive_check, ts

log = logging.getLogger("legend.apply")

QUESTIONS = [
    "اسمك وعمرك",
    "خبرتك السابقة في الإدارة",
    "ليه عايز تنضم لفريقنا؟",
    "ساعات تواجدك يومياً",
    "حاجة تحب تضيفها (اختياري)",
]


def can_review(member: discord.Member, reviewer_role_id: Optional[int]) -> bool:
    if member.guild_permissions.manage_guild or member.guild_permissions.administrator:
        return True
    return bool(reviewer_role_id) and any(r.id == reviewer_role_id for r in member.roles)


# ============================================================== Modals
class ApplicationModal(discord.ui.Modal, title="طلب تقديم للإدارة"):
    q1 = discord.ui.TextInput(label=QUESTIONS[0], max_length=100, placeholder="مثال: أحمد، 20 سنة")
    q2 = discord.ui.TextInput(label=QUESTIONS[1], style=discord.TextStyle.paragraph, max_length=500)
    q3 = discord.ui.TextInput(label=QUESTIONS[2], style=discord.TextStyle.paragraph, max_length=600)
    q4 = discord.ui.TextInput(label=QUESTIONS[3], max_length=100)
    q5 = discord.ui.TextInput(label=QUESTIONS[4], style=discord.TextStyle.paragraph, max_length=400, required=False)

    def __init__(self, bot: commands.Bot):
        super().__init__()
        self.bot = bot

    async def on_submit(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        assert guild is not None
        db = self.bot.db
        review_id = await db.get_int(guild.id, "app_review_channel")
        review_ch = guild.get_channel(review_id) if review_id else None
        if not isinstance(review_ch, discord.TextChannel):
            await interaction.response.send_message("❌ روم المراجعة مش متحدد، كلم الإدارة.", ephemeral=True)
            return

        answers = [str(self.q1), str(self.q2), str(self.q3), str(self.q4), str(self.q5) or "—"]
        app_id = await db.insert(
            "INSERT INTO applications(guild_id, user_id, answers, status, created_at) VALUES(?,?,?,?,?)",
            (guild.id, interaction.user.id, json.dumps(answers, ensure_ascii=False), "pending", time.time()),
        )

        embed = discord.Embed(title=f"📋 طلب تقديم جديد #{app_id}", color=Colors.GOLD)
        embed.set_author(name=str(interaction.user), icon_url=interaction.user.display_avatar.url)
        embed.set_thumbnail(url=interaction.user.display_avatar.url)
        embed.description = f"المتقدم: {interaction.user.mention}\nتاريخ التقديم: {ts(time.time(), 'f')}"
        for question, answer in zip(QUESTIONS, answers):
            embed.add_field(name=question, value=answer[:1024] or "—", inline=False)
        embed.add_field(name="الحالة", value="⏳ قيد المراجعة", inline=False)
        embed.set_footer(text=f"User ID: {interaction.user.id}")

        try:
            msg = await review_ch.send(embed=embed, view=ReviewView(self.bot))
        except discord.HTTPException:
            await db.execute("DELETE FROM applications WHERE id=?", (app_id,))
            await interaction.response.send_message("❌ معرفتش أبعت الطلب لروم المراجعة.", ephemeral=True)
            return
        await db.execute("UPDATE applications SET message_id=? WHERE id=?", (msg.id, app_id))
        await interaction.response.send_message(
            "✅ تم إرسال طلبك بنجاح! هيتم مراجعته وهنبلغك بالنتيجة في الخاص.", ephemeral=True
        )


class RejectModal(discord.ui.Modal, title="رفض الطلب"):
    reason = discord.ui.TextInput(
        label="سبب الرفض", style=discord.TextStyle.paragraph, max_length=400, required=False,
        placeholder="اكتب السبب (هيتبعت للمتقدم)",
    )

    def __init__(self, bot: commands.Bot, message: discord.Message, row):
        super().__init__()
        self.bot = bot
        self.message = message
        self.row = row

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        cog: Applications = self.bot.get_cog("Applications")  # type: ignore[assignment]
        await cog.finalize(self.message, self.row, False, interaction.user, str(self.reason) or None)
        await interaction.followup.send("❌ تم رفض الطلب.", ephemeral=True)


# ============================================================== Views
class ApplyPanelView(discord.ui.View):
    def __init__(self, bot: commands.Bot):
        super().__init__(timeout=None)
        self.bot = bot

    @discord.ui.button(label="قدّم الآن", emoji="📝", style=discord.ButtonStyle.primary, custom_id="app:open")
    async def open_form(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        guild = interaction.guild
        assert guild is not None
        db = self.bot.db
        if await db.get_setting(guild.id, "app_open", "1") != "1":
            await interaction.response.send_message("🔒 باب التقديم مقفول حالياً.", ephemeral=True)
            return
        pending = await db.fetchone(
            "SELECT id FROM applications WHERE guild_id=? AND user_id=? AND status='pending'",
            (guild.id, interaction.user.id),
        )
        if pending:
            await interaction.response.send_message("⚠️ عندك طلب قيد المراجعة بالفعل، استنى النتيجة.", ephemeral=True)
            return
        await interaction.response.send_modal(ApplicationModal(self.bot))


class ReviewView(discord.ui.View):
    def __init__(self, bot: commands.Bot):
        super().__init__(timeout=None)
        self.bot = bot

    async def _prepare(self, interaction: discord.Interaction):
        guild = interaction.guild
        assert guild is not None and isinstance(interaction.user, discord.Member)
        reviewer_role = await self.bot.db.get_int(guild.id, "app_reviewer_role")
        if not can_review(interaction.user, reviewer_role):
            await interaction.response.send_message("🚫 مش مسموحلك تراجع الطلبات.", ephemeral=True)
            return None
        row = await self.bot.db.fetchone(
            "SELECT * FROM applications WHERE message_id=?", (interaction.message.id if interaction.message else 0,)
        )
        if not row or row["status"] != "pending":
            await interaction.response.send_message("⚠️ الطلب ده اتراجع قبل كده.", ephemeral=True)
            return None
        return row

    @discord.ui.button(label="قبول", emoji="✅", style=discord.ButtonStyle.success, custom_id="app:accept")
    async def accept(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        row = await self._prepare(interaction)
        if not row or not interaction.message:
            return
        await interaction.response.defer(ephemeral=True)
        cog: Applications = self.bot.get_cog("Applications")  # type: ignore[assignment]
        await cog.finalize(interaction.message, row, True, interaction.user, None)
        await interaction.followup.send("✅ تم قبول الطلب.", ephemeral=True)

    @discord.ui.button(label="رفض", emoji="❌", style=discord.ButtonStyle.danger, custom_id="app:reject")
    async def reject(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        row = await self._prepare(interaction)
        if not row or not interaction.message:
            return
        await interaction.response.send_modal(RejectModal(self.bot, interaction.message, row))


# ============================================================== Cog
class Applications(commands.Cog):
    """نظام التقديم الإداري: نموذج (Modal) + مراجعة بأزرار قبول/رفض + إشعار في الخاص."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def cog_load(self) -> None:
        self.bot.add_view(ApplyPanelView(self.bot))
        self.bot.add_view(ReviewView(self.bot))

    async def finalize(
        self,
        message: discord.Message,
        row,
        accepted: bool,
        reviewer: discord.abc.User,
        reason: Optional[str],
    ) -> None:
        db = self.bot.db
        guild = message.guild
        assert guild is not None
        status = "accepted" if accepted else "rejected"
        await db.execute(
            "UPDATE applications SET status=?, reviewer_id=?, reason=? WHERE id=?",
            (status, reviewer.id, reason, row["id"]),
        )

        role_note = ""
        member = guild.get_member(row["user_id"])
        if accepted:
            role_id = await db.get_int(guild.id, "app_role")
            role = guild.get_role(role_id) if role_id else None
            if role and member:
                try:
                    await member.add_roles(role, reason=f"قبول طلب التقديم #{row['id']}")
                    role_note = f" (تم إعطاؤه {role.mention})"
                except discord.HTTPException:
                    role_note = " (⚠️ فشل إعطاء الرتبة)"
            elif role and not member:
                role_note = " (⚠️ العضو غادر السيرفر)"

        if message.embeds:
            embed = message.embeds[0]
            embed.color = Colors.SUCCESS if accepted else Colors.ERROR
            text = ("✅ **مقبول**" if accepted else "❌ **مرفوض**") + f" بواسطة {reviewer.mention}{role_note}"
            if reason:
                text += f"\n**السبب:** {reason}"
            embed.set_field_at(len(embed.fields) - 1, name="الحالة", value=text, inline=False)
            try:
                await message.edit(embed=embed, view=None)
            except discord.HTTPException:
                pass

        user = member or self.bot.get_user(row["user_id"])
        if user:
            dm = discord.Embed(
                title="🎉 تم قبول طلبك!" if accepted else "😔 تم رفض طلبك",
                description=(
                    f"طلب التقديم بتاعك في **{guild.name}** "
                    + ("اتقبل، مبروك وأهلاً بيك في الفريق!" if accepted else "اترفض للأسف.")
                ),
                color=Colors.SUCCESS if accepted else Colors.ERROR,
            )
            if reason:
                dm.add_field(name="السبب", value=reason)
            try:
                await user.send(embed=dm)
            except discord.HTTPException:
                pass

    @app_commands.command(name="apply-setup", description="إنشاء لوحة التقديم الإداري")
    @app_commands.describe(
        channel="الروم اللي هتتبعت فيه لوحة التقديم",
        review_channel="روم مراجعة الطلبات (للإدارة)",
        accept_role="الرتبة اللي تتعطى عند القبول (اختياري)",
        reviewer_role="رتبة مسموحلها تراجع الطلبات (اختياري)",
    )
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.guild_only()
    @app_sensitive_check("manage_guild")
    async def apply_setup(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel,
        review_channel: discord.TextChannel,
        accept_role: Optional[discord.Role] = None,
        reviewer_role: Optional[discord.Role] = None,
    ) -> None:
        assert interaction.guild is not None
        gid = interaction.guild.id
        db = self.bot.db
        await db.set_setting(gid, "app_review_channel", review_channel.id)
        await db.set_setting(gid, "app_role", accept_role.id if accept_role else None)
        await db.set_setting(gid, "app_reviewer_role", reviewer_role.id if reviewer_role else None)
        await db.set_setting(gid, "app_open", "1")

        embed = discord.Embed(
            title="📝 التقديم للإدارة",
            description=(
                "عايز تبقى جزء من فريق الإدارة؟\n"
                "اضغط الزر تحت واملا النموذج بصدق، وهنراجع طلبك ونرد عليك في الخاص.\n\n"
                "**الشروط:**\n• تكون نشيط في السيرفر\n• تلتزم بالقوانين\n• تتعامل باحترام مع الجميع"
            ),
            color=Colors.GOLD,
        )
        embed.set_footer(text=interaction.guild.name)
        try:
            await channel.send(embed=embed, view=ApplyPanelView(self.bot))
        except discord.HTTPException:
            await interaction.response.send_message(f"❌ معرفتش أبعت في {channel.mention}، راجع الصلاحيات.", ephemeral=True)
            return
        await interaction.response.send_message(f"✅ تم إنشاء لوحة التقديم في {channel.mention}.", ephemeral=True)

    @app_commands.command(name="apply-toggle", description="فتح أو قفل باب التقديم")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.guild_only()
    @app_sensitive_check("manage_guild")
    async def apply_toggle(self, interaction: discord.Interaction, open: bool) -> None:
        assert interaction.guild is not None
        await self.bot.db.set_setting(interaction.guild.id, "app_open", "1" if open else "0")
        await interaction.response.send_message(
            "🟢 تم فتح باب التقديم." if open else "🔴 تم قفل باب التقديم.", ephemeral=True
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Applications(bot))