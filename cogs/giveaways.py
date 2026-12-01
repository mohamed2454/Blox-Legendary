from __future__ import annotations

import logging
import random
import time
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands, tasks

from utils.helpers import Colors, app_sensitive_check, format_seconds, parse_duration, ts

log = logging.getLogger("legend.giveaways")


class GiveawayView(discord.ui.View):
    def __init__(self, bot: commands.Bot, disabled: bool = False):
        super().__init__(timeout=None)
        self.bot = bot
        if disabled:
            self.join.disabled = True

    @discord.ui.button(label="اشترك في الجيف أواي", emoji="🎉", style=discord.ButtonStyle.primary, custom_id="giveaway:join")
    async def join(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        cog: Giveaways = self.bot.get_cog("Giveaways")  # type: ignore[assignment]
        await cog.handle_join(interaction)


class Giveaways(commands.Cog):
    """جيف أواي: زر اشتراك، مدة، عدد فائزين، رتبة مطلوبة، إنهاء تلقائي، إعادة سحب."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._last_refresh: dict[int, float] = {}

    giveaway = app_commands.Group(
        name="giveaway",
        description="إدارة الجيف أواي",
        guild_only=True,
        default_permissions=discord.Permissions(manage_guild=True),
    )

    async def cog_load(self) -> None:
        self.bot.add_view(GiveawayView(self.bot))
        self.check_giveaways.start()

    async def cog_unload(self) -> None:
        self.check_giveaways.cancel()

    # ---------------------------------------------------------------- embeds
    def build_embed(self, row, entries: int, winners: Optional[list[int]] = None, ended: bool = False) -> discord.Embed:
        end_time = row["end_time"]
        embed = discord.Embed(title=f"🎁 {row['prize']}", color=Colors.GRAY if ended else Colors.PINK)
        lines = []
        if ended:
            if winners:
                lines.append("🏆 **الفائزين:** " + "، ".join(f"<@{w}>" for w in winners))
            else:
                lines.append("😢 **مفيش فائزين** — مفيش مشتركين كفاية.")
            lines.append(f"⏰ **انتهى:** {ts(end_time, 'f')}")
        else:
            lines.append("اضغط على الزر تحت عشان تشترك! (اضغط تاني للانسحاب)")
            lines.append(f"⏰ **ينتهي:** {ts(end_time, 'R')} ({ts(end_time, 'f')})")
        lines.append(f"👑 **المستضيف:** <@{row['host_id']}>")
        lines.append(f"🏅 **عدد الفائزين:** {row['winners']}")
        lines.append(f"🎟️ **المشتركين:** {entries}")
        if row["required_role"]:
            lines.append(f"🔐 **مطلوب رتبة:** <@&{row['required_role']}>")
        embed.description = "\n".join(lines)
        embed.set_footer(text=f"Giveaway ID: {row['id']}" + (" • انتهى" if ended else ""))
        return embed

    async def count_entries(self, giveaway_id: int) -> int:
        row = await self.bot.db.fetchone("SELECT COUNT(*) AS c FROM giveaway_entries WHERE giveaway_id=?", (giveaway_id,))
        return int(row["c"]) if row else 0

    # ----------------------------------------------------------------- join
    async def handle_join(self, interaction: discord.Interaction) -> None:
        db = self.bot.db
        message = interaction.message
        row = await db.fetchone("SELECT * FROM giveaways WHERE message_id=?", (message.id if message else 0,))
        if not row or row["ended"]:
            await interaction.response.send_message("⚠️ الجيف أواي ده خلص.", ephemeral=True)
            return
        assert isinstance(interaction.user, discord.Member)
        if row["required_role"] and not any(r.id == row["required_role"] for r in interaction.user.roles):
            await interaction.response.send_message(
                f"🔐 لازم تكون معاك رتبة <@&{row['required_role']}> عشان تشترك.", ephemeral=True
            )
            return

        existing = await db.fetchone(
            "SELECT 1 FROM giveaway_entries WHERE giveaway_id=? AND user_id=?", (row["id"], interaction.user.id)
        )
        if existing:
            await db.execute("DELETE FROM giveaway_entries WHERE giveaway_id=? AND user_id=?", (row["id"], interaction.user.id))
            text = "👋 تم انسحابك من الجيف أواي."
        else:
            await db.execute("INSERT OR IGNORE INTO giveaway_entries VALUES(?,?)", (row["id"], interaction.user.id))
            text = "✅ تم تسجيلك في الجيف أواي، بالتوفيق! 🍀"
        await interaction.response.send_message(text, ephemeral=True)

        now = time.time()
        if message and now - self._last_refresh.get(row["id"], 0) >= 5:
            self._last_refresh[row["id"]] = now
            try:
                await message.edit(embed=self.build_embed(row, await self.count_entries(row["id"])))
            except discord.HTTPException:
                pass

    # ------------------------------------------------------------------ end
    async def _valid_entries(self, guild: discord.Guild, giveaway_id: int, exclude: Optional[set[int]] = None) -> list[int]:
        rows = await self.bot.db.fetchall("SELECT user_id FROM giveaway_entries WHERE giveaway_id=?", (giveaway_id,))
        exclude = exclude or set()
        return [r["user_id"] for r in rows if r["user_id"] not in exclude and guild.get_member(r["user_id"])]

    async def _get_message(self, guild: discord.Guild, row) -> tuple[Optional[discord.abc.Messageable], Optional[discord.Message]]:
        channel = guild.get_channel(row["channel_id"])
        if not isinstance(channel, discord.TextChannel):
            return None, None
        try:
            return channel, await channel.fetch_message(row["message_id"])
        except discord.HTTPException:
            return channel, None

    async def end_giveaway(self, giveaway_id: int) -> bool:
        """ينهي الجيف أواي. يرجع False لو خلص قبل كده."""
        db = self.bot.db
        claimed = await db.execute("UPDATE giveaways SET ended=1 WHERE id=? AND ended=0", (giveaway_id,))
        if not claimed:
            return False
        row = await db.fetchone("SELECT * FROM giveaways WHERE id=?", (giveaway_id,))
        guild = self.bot.get_guild(row["guild_id"]) if row else None
        if not row or not guild:
            return True

        pool = await self._valid_entries(guild, giveaway_id)
        winners = random.sample(pool, min(row["winners"], len(pool)))
        await db.execute("UPDATE giveaways SET winner_ids=? WHERE id=?", (",".join(map(str, winners)), giveaway_id))
        total = await self.count_entries(giveaway_id)

        channel, message = await self._get_message(guild, row)
        if message:
            try:
                await message.edit(embed=self.build_embed(row, total, winners, ended=True), view=GiveawayView(self.bot, disabled=True))
            except discord.HTTPException:
                pass
        if channel:
            try:
                if winners:
                    mentions = " ".join(f"<@{w}>" for w in winners)
                    text = f"🎊 مبروك {mentions}! كسبتوا **{row['prize']}** 🎉"
                else:
                    text = f"😢 الجيف أواي على **{row['prize']}** خلص ومفيش مشتركين كفاية."
                await channel.send(text, reference=message) if message else await channel.send(text)  # type: ignore[arg-type]
            except discord.HTTPException:
                pass
        return True

    @tasks.loop(seconds=10)
    async def check_giveaways(self) -> None:
        rows = await self.bot.db.fetchall(
            "SELECT id FROM giveaways WHERE ended=0 AND message_id!=0 AND end_time<=?", (int(time.time()),)
        )
        for r in rows:
            try:
                await self.end_giveaway(r["id"])
            except Exception:
                log.exception("فشل إنهاء الجيف أواي %s", r["id"])

    @check_giveaways.before_loop
    async def _before(self) -> None:
        await self.bot.wait_until_ready()

    # -------------------------------------------------------------- commands
    @giveaway.command(name="start", description="ابدأ جيف أواي جديد")
    @app_commands.describe(
        prize="الجائزة",
        duration="المدة: مثال 30m أو 2h أو 1d أو 1h30m",
        winners="عدد الفائزين",
        channel="الروم (الافتراضي: الروم الحالي)",
        required_role="رتبة مطلوبة للاشتراك (اختياري)",
    )
    @app_sensitive_check("manage_guild")
    async def start(
        self,
        interaction: discord.Interaction,
        prize: app_commands.Range[str, 1, 200],
        duration: str,
        winners: app_commands.Range[int, 1, 20] = 1,
        channel: Optional[discord.TextChannel] = None,
        required_role: Optional[discord.Role] = None,
    ) -> None:
        assert interaction.guild is not None
        seconds = parse_duration(duration)
        if seconds is None or seconds < 10 or seconds > 30 * 86400:
            await interaction.response.send_message(
                "❌ المدة غلط. استخدم صيغة زي `30m` أو `2h` أو `1d` أو `1h30m` (من 10 ثواني لـ 30 يوم).", ephemeral=True
            )
            return
        target = channel or interaction.channel
        if not isinstance(target, discord.TextChannel):
            await interaction.response.send_message("❌ اختار روم نصي.", ephemeral=True)
            return
        perms = target.permissions_for(interaction.guild.me)
        if not (perms.send_messages and perms.embed_links):
            await interaction.response.send_message(f"⚠️ مش قادر أبعت في {target.mention}.", ephemeral=True)
            return

        await interaction.response.defer(ephemeral=True)
        db = self.bot.db
        end_time = int(time.time()) + seconds
        gid = await db.insert(
            "INSERT INTO giveaways(guild_id, channel_id, host_id, prize, winners, end_time, required_role) "
            "VALUES(?,?,?,?,?,?,?)",
            (interaction.guild.id, target.id, interaction.user.id, prize, winners, end_time,
             required_role.id if required_role else None),
        )
        row = await db.fetchone("SELECT * FROM giveaways WHERE id=?", (gid,))
        try:
            msg = await target.send(content="🎉 **جيف أواي جديد!** 🎉", embed=self.build_embed(row, 0), view=GiveawayView(self.bot))
        except discord.HTTPException:
            await db.execute("DELETE FROM giveaways WHERE id=?", (gid,))
            await interaction.followup.send("❌ فشل إرسال الجيف أواي.", ephemeral=True)
            return
        await db.execute("UPDATE giveaways SET message_id=? WHERE id=?", (msg.id, gid))
        await interaction.followup.send(
            f"✅ تم بدء الجيف أواي في {target.mention} — هينتهي بعد **{format_seconds(seconds)}** (ID: `{gid}`).",
            ephemeral=True,
        )

    @giveaway.command(name="end", description="إنهاء جيف أواي فوراً")
    @app_commands.describe(giveaway_id="رقم الجيف أواي (ID)")
    @app_sensitive_check("manage_guild")
    async def end(self, interaction: discord.Interaction, giveaway_id: int) -> None:
        assert interaction.guild is not None
        row = await self.bot.db.fetchone("SELECT * FROM giveaways WHERE id=? AND guild_id=?", (giveaway_id, interaction.guild.id))
        if not row:
            await interaction.response.send_message("❌ مفيش جيف أواي بالرقم ده.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        if await self.end_giveaway(giveaway_id):
            await interaction.followup.send("✅ تم إنهاء الجيف أواي.", ephemeral=True)
        else:
            await interaction.followup.send("⚠️ الجيف أواي ده منتهي بالفعل.", ephemeral=True)

    @giveaway.command(name="reroll", description="اسحب فائز جديد لجيف أواي منتهي")
    @app_commands.describe(giveaway_id="رقم الجيف أواي (ID)", count="عدد الفائزين الجدد")
    @app_sensitive_check("manage_guild")
    async def reroll(
        self, interaction: discord.Interaction, giveaway_id: int, count: app_commands.Range[int, 1, 20] = 1
    ) -> None:
        assert interaction.guild is not None
        db = self.bot.db
        row = await db.fetchone("SELECT * FROM giveaways WHERE id=? AND guild_id=?", (giveaway_id, interaction.guild.id))
        if not row:
            await interaction.response.send_message("❌ مفيش جيف أواي بالرقم ده.", ephemeral=True)
            return
        if not row["ended"]:
            await interaction.response.send_message("⚠️ الجيف أواي لسه شغال، استخدم `/giveaway end` الأول.", ephemeral=True)
            return
        old = {int(x) for x in row["winner_ids"].split(",") if x}
        pool = await self._valid_entries(interaction.guild, giveaway_id, exclude=old)
        if not pool:
            await interaction.response.send_message("😢 مفيش مشتركين تانيين نسحب منهم.", ephemeral=True)
            return
        new = random.sample(pool, min(count, len(pool)))
        await db.execute(
            "UPDATE giveaways SET winner_ids=? WHERE id=?", (",".join(map(str, list(old) + new)), giveaway_id)
        )
        mentions = " ".join(f"<@{w}>" for w in new)
        await interaction.response.send_message(f"🔄 الفائز الجديد: {mentions} — مبروك! كسبت **{row['prize']}** 🎉")

    @giveaway.command(name="list", description="عرض الجيف أواي الشغالة حالياً")
    @app_sensitive_check("manage_guild")
    async def list_active(self, interaction: discord.Interaction) -> None:
        assert interaction.guild is not None
        rows = await self.bot.db.fetchall(
            "SELECT * FROM giveaways WHERE guild_id=? AND ended=0 AND message_id!=0 ORDER BY end_time", (interaction.guild.id,)
        )
        if not rows:
            await interaction.response.send_message("مفيش جيف أواي شغال دلوقتي 💤", ephemeral=True)
            return
        lines = [
            f"**#{r['id']}** — {r['prize']} • ينتهي {ts(r['end_time'], 'R')} • <#{r['channel_id']}>" for r in rows[:15]
        ]
        await interaction.response.send_message(
            embed=discord.Embed(title="🎁 الجيف أواي الشغالة", description="\n".join(lines), color=Colors.PINK),
            ephemeral=True,
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Giveaways(bot))