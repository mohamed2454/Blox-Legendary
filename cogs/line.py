from __future__ import annotations

import logging
from typing import Literal

import discord
from discord import app_commands
from discord.ext import commands

from utils.helpers import asset_file, sensitive_check

log = logging.getLogger("legend.line")

# أي رسالة نصها بالظبط واحدة من الكلمات دي بتتمسح ويتبعت مكانها صورة الخط
TRIGGERS = {"خط", "line", "-خط"}


class Line(commands.Cog):
    """اكتب `خط` في أي روم: البوت يمسح رسالتك ويبعت صورة الخط الخاصة بالسيرفر."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.author.bot or not message.guild or not isinstance(message.author, discord.Member):
            return
        if message.content.strip().lower() not in TRIGGERS:
            return

        mode = await self.bot.db.get_setting(message.guild.id, "line_mode", "staff")
        if mode != "everyone" and not message.author.guild_permissions.manage_messages:
            return

        channel = message.channel
        me = message.guild.me
        perms = channel.permissions_for(me)  # type: ignore[union-attr]
        if not (perms.send_messages and perms.attach_files):
            return

        reference = None
        if message.reference and message.reference.message_id:
            reference = discord.MessageReference(
                message_id=message.reference.message_id,
                channel_id=message.channel.id,
                fail_if_not_exists=False,
            )

        if perms.manage_messages:
            try:
                await message.delete()
            except discord.HTTPException:
                pass
        try:
            await channel.send(file=asset_file("line.png"), reference=reference)  # type: ignore[union-attr, arg-type]
        except discord.HTTPException:
            log.warning("فشل إرسال صورة الخط في %s", channel.id)

    @commands.hybrid_command(name="linemode", description="مين يقدر يستخدم أمر الخط: الإدارة بس ولا كل الأعضاء")
    @app_commands.describe(mode="staff = الإدارة بس | everyone = كل الأعضاء")
    @commands.guild_only()
    @sensitive_check("manage_guild")
    async def linemode(self, ctx: commands.Context, mode: Literal["staff", "everyone"]) -> None:
        assert ctx.guild is not None
        await self.bot.db.set_setting(ctx.guild.id, "line_mode", mode)
        text = "كل الأعضاء" if mode == "everyone" else "أصحاب صلاحية إدارة الرسائل بس"
        await ctx.send(f"✅ أمر الخط (اكتب `خط`) متاح لـ **{text}**.", ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Line(bot))