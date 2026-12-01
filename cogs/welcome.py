from __future__ import annotations

import logging
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from utils.helpers import BRAND, Colors, app_sensitive_check, asset_file

log = logging.getLogger("legend.welcome")

DEFAULT_WELCOME = (
    "أهلاً بيك {user} في **{server}** 🎉\n"
    "إنت العضو رقم **{count}**، نورتنا وإن شاء الله تقضي وقت حلو معانا!"
)
DEFAULT_LEAVE = "👋 **{name}** غادر السيرفر.. هنفتقدك!"


def render(text: str, member: discord.Member) -> str:
    return (
        text.replace("{user}", member.mention)
        .replace("{name}", member.display_name)
        .replace("{server}", member.guild.name)
        .replace("{count}", str(member.guild.member_count or 0))
    )


class Welcome(commands.Cog):
    """نظام الترحيب والمغادرة + الرتبة التلقائية."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    welcome = app_commands.Group(
        name="welcome",
        description="إعدادات نظام الترحيب",
        guild_only=True,
        default_permissions=discord.Permissions(manage_guild=True),
    )

    # ---------------------------------------------------------------- helpers
    async def build_card(self, member: discord.Member) -> tuple[discord.Embed, list[discord.File]]:
        """رسالة الترحيب = صورة الترحيب بتاعة السيرفر + نص الترحيب."""
        template = await self.bot.db.get_setting(member.guild.id, "welcome_message", DEFAULT_WELCOME)
        embed = discord.Embed(description=render(template or DEFAULT_WELCOME, member), color=Colors.MAIN)
        embed.set_image(url="attachment://welcome.jpg")
        embed.set_thumbnail(url=member.display_avatar.url)
        embed.set_footer(text=f"{BRAND} • {member.guild.name}")
        return embed, [asset_file("welcome.jpg")]

    async def send_welcome(self, member: discord.Member, channel: discord.abc.Messageable) -> None:
        embed, files = await self.build_card(member)
        await channel.send(content=member.mention, embed=embed, files=files)

    # -------------------------------------------------------------- listeners
    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member) -> None:
        if member.bot:
            return
        db = self.bot.db
        guild = member.guild

        role_id = await db.get_int(guild.id, "welcome_role")
        if role_id and (role := guild.get_role(role_id)):
            try:
                await member.add_roles(role, reason="رتبة تلقائية للأعضاء الجدد")
            except discord.HTTPException:
                log.warning("مقدرتش أعطي الرتبة التلقائية في %s", guild.id)

        channel_id = await db.get_int(guild.id, "welcome_channel")
        channel = guild.get_channel(channel_id) if channel_id else None
        if isinstance(channel, discord.TextChannel):
            try:
                await self.send_welcome(member, channel)
            except Exception:
                log.exception("فشل إرسال رسالة الترحيب")

        if await db.get_setting(guild.id, "welcome_dm", "0") == "1":
            try:
                dm_embed = discord.Embed(
                    title=f"أهلاً بيك في {guild.name} 👋",
                    description="سعيدين إنك معانا! اقرا القوانين واستمتع بوقتك.",
                    color=Colors.MAIN,
                )
                dm_embed.set_thumbnail(url="attachment://logo.png")
                await member.send(embed=dm_embed, file=asset_file("logo.png"))
            except discord.HTTPException:
                pass

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member) -> None:
        if member.bot:
            return
        channel_id = await self.bot.db.get_int(member.guild.id, "leave_channel")
        channel = member.guild.get_channel(channel_id) if channel_id else None
        if isinstance(channel, discord.TextChannel):
            text = await self.bot.db.get_setting(member.guild.id, "leave_message", DEFAULT_LEAVE)
            embed = discord.Embed(description=render(text or DEFAULT_LEAVE, member), color=Colors.ERROR)
            embed.set_thumbnail(url=member.display_avatar.url)
            embed.set_footer(text=f"عدد الأعضاء الآن: {member.guild.member_count}")
            try:
                await channel.send(embed=embed)
            except discord.HTTPException:
                pass

    # --------------------------------------------------------------- commands
    @welcome.command(name="setup", description="تفعيل الترحيب في روم معين")
    @app_commands.describe(
        channel="روم الترحيب",
        role="رتبة تتعطى تلقائياً للأعضاء الجدد (اختياري)",
        message="رسالة مخصصة، تقدر تستخدم {user} {name} {server} {count}",
    )
    @app_sensitive_check("manage_guild")
    async def setup(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel,
        role: Optional[discord.Role] = None,
        message: Optional[str] = None,
    ) -> None:
        assert interaction.guild is not None
        perms = channel.permissions_for(interaction.guild.me)
        if not (perms.send_messages and perms.embed_links and perms.attach_files):
            await interaction.response.send_message(
                f"⚠️ محتاج صلاحيات **إرسال رسائل + تضمين روابط + إرفاق ملفات** في {channel.mention}.",
                ephemeral=True,
            )
            return

        db = self.bot.db
        gid = interaction.guild.id
        await db.set_setting(gid, "welcome_channel", channel.id)
        if message:
            await db.set_setting(gid, "welcome_message", message)

        note = ""
        if role:
            if role.managed or role >= interaction.guild.me.top_role:
                note = f"\n⚠️ مقدرش أعطي {role.mention} لأنها أعلى من رتبتي أو رتبة خاصة. ارفع رتبة البوت فوقها."
            else:
                await db.set_setting(gid, "welcome_role", role.id)

        await interaction.response.send_message(
            f"✅ تم تفعيل الترحيب في {channel.mention}.\nجرب `/welcome test` عشان تشوف الشكل.{note}",
            ephemeral=True,
        )

    @welcome.command(name="leave", description="تحديد روم رسائل المغادرة (سيبه فاضي للإيقاف)")
    @app_commands.describe(channel="روم المغادرة", message="رسالة مخصصة، تقدر تستخدم {name} {server} {count}")
    @app_sensitive_check("manage_guild")
    async def leave(
        self,
        interaction: discord.Interaction,
        channel: Optional[discord.TextChannel] = None,
        message: Optional[str] = None,
    ) -> None:
        assert interaction.guild is not None
        gid = interaction.guild.id
        await self.bot.db.set_setting(gid, "leave_channel", channel.id if channel else None)
        if message:
            await self.bot.db.set_setting(gid, "leave_message", message)
        text = f"✅ رسائل المغادرة هتتبعت في {channel.mention}." if channel else "✅ تم إيقاف رسائل المغادرة."
        await interaction.response.send_message(text, ephemeral=True)

    @welcome.command(name="dm", description="تشغيل/إيقاف رسالة الترحيب في الخاص")
    @app_sensitive_check("manage_guild")
    async def dm(self, interaction: discord.Interaction, enabled: bool) -> None:
        assert interaction.guild is not None
        await self.bot.db.set_setting(interaction.guild.id, "welcome_dm", "1" if enabled else "0")
        await interaction.response.send_message(
            "✅ تم " + ("تشغيل" if enabled else "إيقاف") + " الترحيب في الخاص.", ephemeral=True
        )

    @welcome.command(name="test", description="تجربة رسالة الترحيب عليك")
    @app_sensitive_check("manage_guild")
    async def test(self, interaction: discord.Interaction) -> None:
        assert isinstance(interaction.user, discord.Member)
        await interaction.response.defer(ephemeral=True)
        embed, files = await self.build_card(interaction.user)
        await interaction.followup.send(embed=embed, files=files, ephemeral=True)

    @welcome.command(name="disable", description="إيقاف نظام الترحيب بالكامل")
    @app_sensitive_check("manage_guild")
    async def disable(self, interaction: discord.Interaction) -> None:
        assert interaction.guild is not None
        for key in ("welcome_channel", "welcome_role", "welcome_message", "welcome_dm"):
            await self.bot.db.set_setting(interaction.guild.id, key, None)
        await interaction.response.send_message("✅ تم إيقاف نظام الترحيب.", ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Welcome(bot))