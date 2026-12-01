from __future__ import annotations

import logging
import os
import sys
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv

from database import Database
from utils.helpers import PREFIX

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("legend")

COGS = [
    "cogs.welcome",
    "cogs.tickets",
    "cogs.roles",
    "cogs.line",
    "cogs.applications",
    "cogs.economy",
    "cogs.xshop",
    "cogs.games",
    "cogs.invites",
    "cogs.giveaways",
    "cogs.levels",
    "cogs.moderation",
    "cogs.utility",
]


class LegendBot(commands.Bot):
    def __init__(self) -> None:
        intents = discord.Intents.default()
        intents.members = True          # لازم تفعله من Developer Portal
        intents.invites = True          # تتبع الدعوات (مش محتاج تفعيل من البورتال)
        intents.message_content = True  # لازم تفعله من Developer Portal
        super().__init__(
            command_prefix=commands.when_mentioned_or(PREFIX),
            case_insensitive=True,
            strip_after_prefix=True,
            intents=intents,
            help_command=None,
            allowed_mentions=discord.AllowedMentions(everyone=False, roles=False, users=True, replied_user=False),
        )
        self.db = Database(os.path.join(BASE_DIR, "data", "bot.db"))
        self.started_at = discord.utils.utcnow()
        self.tree.on_error = self.on_app_command_error

    async def setup_hook(self) -> None:
        await self.db.connect()
        for ext in COGS:
            try:
                await self.load_extension(ext)
                log.info("✅ تم تحميل %s", ext)
            except Exception:
                log.exception("❌ فشل تحميل %s", ext)

        dev_guild = os.getenv("DEV_GUILD_ID", "").strip()
        if dev_guild.isdigit():
            guild = discord.Object(id=int(dev_guild))
            self.tree.copy_global_to(guild=guild)
            synced = await self.tree.sync(guild=guild)
            log.info("تم مزامنة %d أمر مع سيرفر التجربة", len(synced))
        else:
            synced = await self.tree.sync()
            log.info("تم مزامنة %d أمر (عام)", len(synced))

    async def on_ready(self) -> None:
        assert self.user is not None
        log.info("🚀 البوت شغال باسم %s (ID: %s) | %d سيرفر", self.user, self.user.id, len(self.guilds))

    async def close(self) -> None:
        await self.db.close()
        await super().close()

    # ------------------------------------------------------------- الأخطاء
    @staticmethod
    def _error_text(error: Exception) -> Optional[str]:
        """يحول الخطأ لرسالة عربي مفهومة. يرجع None لو الخطأ مش متوقع."""
        if isinstance(error, (app_commands.MissingPermissions, commands.MissingPermissions)):
            return "🚫 ما عندكش الصلاحيات الكافية لاستخدام الأمر ده."
        if isinstance(error, (app_commands.BotMissingPermissions, commands.BotMissingPermissions)):
            perms = "، ".join(error.missing_permissions)
            return f"⚠️ أنا محتاج الصلاحيات دي عشان أنفذ الأمر: `{perms}`"
        if isinstance(error, (app_commands.CommandOnCooldown, commands.CommandOnCooldown)):
            return f"⏳ استنى **{error.retry_after:.0f}** ثانية وجرب تاني."
        if isinstance(error, (app_commands.NoPrivateMessage, commands.NoPrivateMessage)):
            return "📍 الأمر ده بيشتغل جوه السيرفرات بس."
        if isinstance(error, (app_commands.CheckFailure, commands.CheckFailure)):
            return "🚫 مش مسموحلك تستخدم الأمر ده."
        if isinstance(error, discord.Forbidden):
            return "⚠️ ماقدرتش أنفذ الأمر، تأكد إن رتبتي وصلاحياتي أعلى من الهدف."
        return None

    @staticmethod
    def _unwrap(error: Exception) -> Exception:
        """يفك الأخطاء المغلّفة (CommandInvokeError / HybridCommandError) ويرجع الخطأ الأصلي."""
        for _ in range(4):
            if isinstance(error, (commands.HybridCommandError, commands.CommandInvokeError, app_commands.CommandInvokeError)):
                error = error.original  # type: ignore[assignment]
            else:
                break
        return error

    async def on_app_command_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError) -> None:
        error = self._unwrap(error)  # type: ignore[assignment]
        msg = self._error_text(error)
        if msg is None:
            cmd = interaction.command.qualified_name if interaction.command else "?"
            log.error("خطأ في الأمر %s", cmd, exc_info=error)
            msg = "❌ حصل خطأ غير متوقع، جرب تاني بعد شوية."
        try:
            if interaction.response.is_done():
                await interaction.followup.send(msg, ephemeral=True)
            else:
                await interaction.response.send_message(msg, ephemeral=True)
        except discord.HTTPException:
            pass

    async def on_command_error(self, ctx: commands.Context, error: commands.CommandError) -> None:
        """أخطاء أوامر البريفكس `--` وأوامر الـ hybrid."""
        if isinstance(error, commands.CommandNotFound):
            return
        error = self._unwrap(error)  # type: ignore[assignment]

        if isinstance(error, commands.MissingRequiredArgument):
            usage = f"{PREFIX}{ctx.command.qualified_name} {ctx.command.signature}".strip() if ctx.command else ""
            msg = f"❌ ناقصك معلومة: `{error.param.name}`\nالاستخدام: `{usage}`"
        elif isinstance(error, (commands.MemberNotFound, commands.UserNotFound)):
            msg = "❌ معرفتش ألاقي العضو ده. منشنه أو اكتب الـ ID بتاعه."
        elif isinstance(error, commands.RoleNotFound):
            msg = "❌ معرفتش ألاقي الرتبة دي. منشنها أو اكتب اسمها/الـ ID بتاعها."
        elif isinstance(error, commands.ChannelNotFound):
            msg = "❌ معرفتش ألاقي الروم ده."
        elif isinstance(error, (commands.BadArgument, commands.BadUnionArgument, commands.RangeError)):
            msg = "❌ القيمة اللي كتبتها مش مظبوطة، راجع الأمر وجرب تاني."
        else:
            msg = self._error_text(error)  # type: ignore[arg-type]

        if msg is None:
            name = ctx.command.qualified_name if ctx.command else "?"
            log.error("خطأ في الأمر %s", name, exc_info=error)
            msg = "❌ حصل خطأ غير متوقع، جرب تاني بعد شوية."
        try:
            await ctx.send(msg, ephemeral=True)
        except discord.HTTPException:
            pass


def main() -> None:
    token = os.getenv("DISCORD_TOKEN", "").strip()
    if not token or token.startswith("ضع"):
        sys.exit("❌ حط توكن البوت في ملف .env (انسخ .env.example باسم .env وعدله).")
    bot = LegendBot()
    bot.run(token, log_handler=None)


if __name__ == "__main__":
    main()