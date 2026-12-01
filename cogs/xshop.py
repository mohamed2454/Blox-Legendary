from __future__ import annotations

import time
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from utils.helpers import Colors, ts
from utils.xcoin import ITEMS, XCOIN, XNAME, find_item, fmt_x

MAX_SHOP_PRODUCTS = 20  # القائمة المنسدلة حدها 25 خيار (4 أدوات + المنتجات)


async def is_x_staff(bot: commands.Bot, guild: discord.Guild, member: discord.Member) -> bool:
    """صاحب السيرفر + الرتب المحددة بـ `--sensitive add`. لو مفيش رتب محددة: صاحب السيرفر بس."""
    if member.id == guild.owner_id:
        return True
    role_ids = set(await bot.db.get_sensitive_roles(guild.id))  # type: ignore[attr-defined]
    return any(r.id in role_ids for r in member.roles)


def x_staff_check():
    async def predicate(ctx: commands.Context) -> bool:
        if ctx.guild is None or not isinstance(ctx.author, discord.Member):
            raise commands.NoPrivateMessage()
        if not await is_x_staff(ctx.bot, ctx.guild, ctx.author):
            raise commands.CheckFailure("الأمر ده لصاحب السيرفر والرتب المحددة بس (`--sensitive add @رتبة`).")
        return True

    return commands.check(predicate)



# ============================================================== أزرار الطلبات (دايمة)
class OrderButton(discord.ui.DynamicItem[discord.ui.Button], template=r"xorder:(?P<action>deliver|refund):(?P<id>\d+)"):
    """أزرار الإدارة على رسالة الطلب: تم التسليم / رفض واسترجاع (بتفضل شغالة بعد إعادة التشغيل)."""

    def __init__(self, action: str, order_id: int):
        if action == "deliver":
            button = discord.ui.Button(
                label="تم التسليم", emoji="✅", style=discord.ButtonStyle.success,
                custom_id=f"xorder:deliver:{order_id}",
            )
        else:
            button = discord.ui.Button(
                label="رفض واسترجاع", emoji="↩️", style=discord.ButtonStyle.danger,
                custom_id=f"xorder:refund:{order_id}",
            )
        super().__init__(button)
        self.action = action
        self.order_id = order_id

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match, /):
        return cls(match["action"], int(match["id"]))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            return False
        if not await is_x_staff(interaction.client, interaction.guild, interaction.user):  # type: ignore[arg-type]
            await interaction.response.send_message("🚫 الزر ده للإدارة بس.", ephemeral=True)
            return False
        return True

    async def callback(self, interaction: discord.Interaction) -> None:
        assert interaction.guild is not None
        db = interaction.client.db  # type: ignore[attr-defined]
        status = "delivered" if self.action == "deliver" else "refunded"
        changed = await db.execute(
            "UPDATE x_orders SET status=?, handled_by=? WHERE id=? AND guild_id=? AND status='pending'",
            (status, interaction.user.id, self.order_id, interaction.guild.id),
        )
        if not changed:
            await interaction.response.send_message("⚠️ الطلب ده اتعالج قبل كده.", ephemeral=True)
            return
        order = await db.fetchone("SELECT * FROM x_orders WHERE id=?", (self.order_id,))
        if self.action == "refund" and order:
            await db.add_x(interaction.guild.id, order["user_id"], order["price"])
            await db.execute(
                "UPDATE x_products SET stock=stock+1 WHERE id=? AND stock>=0", (order["product_id"],)
            )
        embed = interaction.message.embeds[0].copy() if interaction.message and interaction.message.embeds else discord.Embed()
        if self.action == "deliver":
            embed.color = Colors.SUCCESS
            embed.add_field(name="الحالة", value=f"✅ اتسلّم بواسطة {interaction.user.mention}", inline=False)
        else:
            embed.color = Colors.ERROR
            embed.add_field(name="الحالة", value=f"↩️ اترفض واتسترجع الـ X بواسطة {interaction.user.mention}", inline=False)
        await interaction.response.edit_message(embed=embed, view=None)
        if order:
            member = interaction.guild.get_member(order["user_id"])
            if member:
                text = (
                    f"✅ طلبك **{order['product_name']}** (#{order['id']}) اتسلّم في **{interaction.guild.name}**."
                    if self.action == "deliver"
                    else f"↩️ طلبك **{order['product_name']}** (#{order['id']}) اترفض ورجعنالك {order['price']} {XCOIN} {XNAME}."
                )
                try:
                    await member.send(text)
                except discord.HTTPException:
                    pass


# ============================================================== سحب بموافقة العضو
class WithdrawView(discord.ui.View):
    """طلب سحب X من عضو — الخصم ما بيتنفذش إلا لما العضو نفسه يدوس موافقة."""

    def __init__(self, cog: "XShop", requester: discord.Member, target: discord.Member, amount: int):
        super().__init__(timeout=300)
        self.cog = cog
        self.requester = requester
        self.target = target
        self.amount = amount
        self.done = False
        self.message: Optional[discord.Message] = None

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.target.id:
            await interaction.response.send_message("الطلب ده مش ليك — العضو المطلوب منه بس هو اللي يقرر.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="موافقة", emoji="✅", style=discord.ButtonStyle.success)
    async def approve(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        assert interaction.guild is not None
        if self.done:
            return
        self.done = True
        self.stop()
        gid = interaction.guild.id
        if not await self.cog.db.try_spend_x(gid, self.target.id, self.amount):
            embed = discord.Embed(description="❌ رصيدك مبقاش كفاية، الطلب اتلغى.", color=Colors.ERROR)
        else:
            await self.cog.db.add_x(gid, self.requester.id, self.amount)
            embed = discord.Embed(
                description=f"✅ {self.target.mention} وافق وتم سحب {fmt_x(self.amount)} وإضافتها لـ {self.requester.mention}.",
                color=Colors.SUCCESS,
            )
        await interaction.response.edit_message(content=None, embed=embed, view=None)

    @discord.ui.button(label="رفض", emoji="✖️", style=discord.ButtonStyle.danger)
    async def decline(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if self.done:
            return
        self.done = True
        self.stop()
        embed = discord.Embed(description=f"✖️ {self.target.mention} رفض طلب السحب، ومفيش حاجة اتخصمت.", color=Colors.ERROR)
        await interaction.response.edit_message(content=None, embed=embed, view=None)

    async def on_timeout(self) -> None:
        if self.done or self.message is None:
            return
        self.done = True
        embed = discord.Embed(description="⌛ انتهت مهلة طلب السحب ومفيش حاجة اتخصمت.", color=Colors.ERROR)
        try:
            await self.message.edit(content=None, embed=embed, view=None)
        except discord.HTTPException:
            pass


# ============================================================== تأكيد الشراء
class ConfirmBuyView(discord.ui.View):
    def __init__(self, cog: "XShop", user_id: int, kind: str, ref: str):
        super().__init__(timeout=60)
        self.cog = cog
        self.user_id = user_id
        self.kind = kind  # item | prod
        self.ref = ref

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("دي مش قايمتك 😅", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="تأكيد الشراء", emoji="✅", style=discord.ButtonStyle.success)
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        assert interaction.guild is not None and isinstance(interaction.user, discord.Member)
        self.stop()
        if self.kind == "item":
            ok, text = await self.cog.buy_item(interaction.guild, interaction.user, self.ref, 1)
        else:
            ok, text = await self.cog.buy_product(interaction.guild, interaction.user, int(self.ref))
        await interaction.response.edit_message(content=text, embed=None, view=None)

    @discord.ui.button(label="إلغاء", emoji="✖️", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        self.stop()
        await interaction.response.edit_message(content="تم الإلغاء.", embed=None, view=None)


class ShopSelect(discord.ui.Select):
    def __init__(self, cog: "XShop", products: list):
        self.cog = cog
        options = [
            discord.SelectOption(
                label=f"{d['name']} — {d['price']} X", value=f"item:{k}", emoji=d["emoji"], description=d["desc"][:100]
            )
            for k, d in ITEMS.items()
        ]
        for p in products[:MAX_SHOP_PRODUCTS]:
            options.append(
                discord.SelectOption(
                    label=f"{p['name'][:70]} — {p['price']} X", value=f"prod:{p['id']}", emoji="🤖",
                    description=(p["description"] or "منتج من الإدارة")[:100],
                )
            )
        super().__init__(placeholder="اختار حاجة تشتريها بـ X…", options=options, min_values=1, max_values=1)

    async def callback(self, interaction: discord.Interaction) -> None:
        kind, ref = self.values[0].split(":", 1)
        if kind == "item":
            d = ITEMS[ref]
            text = f"هتشتري {d['emoji']} **{d['name']}** بـ {fmt_x(d['price'])}؟"
        else:
            assert interaction.guild is not None
            p = await self.cog.bot.db.fetchone(  # type: ignore[attr-defined]
                "SELECT * FROM x_products WHERE id=? AND guild_id=? AND active=1", (int(ref), interaction.guild.id)
            )
            if not p:
                await interaction.response.send_message("❌ المنتج ده مش متاح.", ephemeral=True)
                return
            text = f"هتشتري 🤖 **{p['name']}** بـ {fmt_x(p['price'])}؟\n(الإدارة هتستلم طلبك وتتواصل معاك)"
        await interaction.response.send_message(
            text, view=ConfirmBuyView(self.cog, interaction.user.id, kind, ref), ephemeral=True
        )


class ShopView(discord.ui.View):
    def __init__(self, cog: "XShop", products: list):
        super().__init__(timeout=180)
        self.add_item(ShopSelect(cog, products))


# ============================================================== الكوج
class XShop(commands.Cog):
    """عملة X: محفظة، صرف من الفلوس، متجر أدوات الروليت، ومنتجات (بوتات) من الإدارة."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def cog_load(self) -> None:
        self.bot.add_dynamic_items(OrderButton)

    async def cog_unload(self) -> None:
        self.bot.remove_dynamic_items(OrderButton)

    @property
    def db(self):
        return self.bot.db  # type: ignore[attr-defined]

    # ------------------------------------------------------------ منطق الشراء
    async def buy_item(self, guild: discord.Guild, user: discord.Member, key: str, qty: int) -> tuple[bool, str]:
        d = ITEMS[key]
        total = d["price"] * qty
        if not await self.db.try_spend_x(guild.id, user.id, total):
            bal = await self.db.get_x(guild.id, user.id)
            return False, f"❌ رصيدك {fmt_x(bal)} ومش كفاية (محتاج {fmt_x(total)})."
        await self.db.add_item(guild.id, user.id, key, qty)
        bal = await self.db.get_x(guild.id, user.id)
        return True, f"✅ اشتريت **{qty}×** {d['emoji']} {d['name']} بـ {fmt_x(total)}\nرصيدك الآن: {fmt_x(bal)}"

    async def buy_product(self, guild: discord.Guild, user: discord.Member, product_id: int) -> tuple[bool, str]:
        p = await self.db.fetchone(
            "SELECT * FROM x_products WHERE id=? AND guild_id=? AND active=1", (product_id, guild.id)
        )
        if not p:
            return False, "❌ المنتج ده مش موجود."
        channel_id = await self.db.get_int(guild.id, "x_orders_channel")
        channel = guild.get_channel(channel_id) if channel_id else None
        if not isinstance(channel, discord.TextChannel):
            return False, "⚠️ الإدارة لسه ما حددتش روم الطلبات (`/x-setup orders_channel:`). كلّم الإدارة."
        if not await self.db.try_spend_x(guild.id, user.id, p["price"]):
            bal = await self.db.get_x(guild.id, user.id)
            return False, f"❌ رصيدك {fmt_x(bal)} ومش كفاية (محتاج {fmt_x(p['price'])})."
        if not await self.db.take_product_stock(guild.id, product_id):
            await self.db.add_x(guild.id, user.id, p["price"])
            return False, "❌ المنتج ده خلص من المخزون، ورجعنالك الـ X."
        order_id = await self.db.insert(
            "INSERT INTO x_orders(guild_id, user_id, product_id, product_name, price, created_at) VALUES(?,?,?,?,?,?)",
            (guild.id, user.id, product_id, p["name"], p["price"], time.time()),
        )
        embed = discord.Embed(title=f"🛒 طلب جديد #{order_id}", color=Colors.GOLD)
        embed.add_field(name="المشتري", value=f"{user.mention} (`{user.id}`)", inline=True)
        embed.add_field(name="المنتج", value=p["name"], inline=True)
        embed.add_field(name="السعر", value=fmt_x(p["price"]), inline=True)
        if p["description"]:
            embed.add_field(name="الوصف", value=p["description"], inline=False)
        embed.add_field(name="الوقت", value=ts(time.time(), "F"), inline=False)
        embed.set_thumbnail(url=user.display_avatar.url)
        view = discord.ui.View(timeout=None)
        view.add_item(OrderButton("deliver", order_id))
        view.add_item(OrderButton("refund", order_id))
        try:
            msg = await channel.send(embed=embed, view=view)
        except discord.HTTPException:
            await self.db.execute("UPDATE x_orders SET status='cancelled' WHERE id=?", (order_id,))
            await self.db.add_x(guild.id, user.id, p["price"])
            await self.db.execute("UPDATE x_products SET stock=stock+1 WHERE id=? AND stock>=0", (product_id,))
            return False, "⚠️ ماقدرتش أبعت الطلب لروم الإدارة (صلاحيات؟). رجعنالك الـ X."
        await self.db.execute("UPDATE x_orders SET message_id=? WHERE id=?", (msg.id, order_id))
        return True, (
            f"✅ طلبك **{p['name']}** (#{order_id}) اتسجل وخصمنا {fmt_x(p['price'])}.\n"
            "الإدارة هتتواصل معاك وتسلّمهولك، ولو اتأخروا افتح تذكرة."
        )

    async def shop_embed(self, guild: discord.Guild) -> tuple[discord.Embed, list]:
        products = await self.db.fetchall(
            "SELECT * FROM x_products WHERE guild_id=? AND active=1 ORDER BY id LIMIT ?",
            (guild.id, MAX_SHOP_PRODUCTS),
        )
        embed = discord.Embed(title=f"{XCOIN} متجر {XNAME}", color=Colors.MAIN)
        lines = [f"{d['emoji']} **{d['name']}** — {fmt_x(d['price'])}\n└ {d['desc']}" for d in ITEMS.values()]
        embed.add_field(name="⚔️ أدوات الروليت", value="\n".join(lines), inline=False)
        if products:
            plines = []
            for p in products:
                stock = "" if p["stock"] < 0 else f" • متبقي {p['stock']}"
                desc = f"\n└ {p['description']}" if p["description"] else ""
                plines.append(f"🤖 **{p['name']}** (#{p['id']}) — {fmt_x(p['price'])}{stock}{desc}")
            embed.add_field(name="🤖 منتجات من الإدارة", value="\n".join(plines), inline=False)
        return embed, list(products)

    # ------------------------------------------------------------ أوامر المستخدمين
    @commands.hybrid_command(name="xbal", aliases=["x", "اكس", "رصيد_اكس"], description=f"شوف رصيد {XNAME} بتاعك")
    @app_commands.describe(member="العضو (الافتراضي: إنت)")
    @commands.guild_only()
    async def xbal(self, ctx: commands.Context, member: Optional[discord.Member] = None) -> None:
        assert ctx.guild is not None
        target = member or ctx.author
        x = await self.db.get_x(ctx.guild.id, target.id)
        embed = discord.Embed(color=Colors.MAIN)
        embed.description = f"{XCOIN} رصيد {XNAME} عند {target.mention}: {fmt_x(x)}"
        embed.set_thumbnail(url=target.display_avatar.url)
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="shop", aliases=["متجر", "المتجر"], description=f"متجر {XNAME}: أدوات الروليت والمنتجات")
    @commands.guild_only()
    async def shop(self, ctx: commands.Context) -> None:
        assert ctx.guild is not None
        embed, products = await self.shop_embed(ctx.guild)
        await ctx.send(embed=embed, view=ShopView(self, products))

    @commands.hybrid_command(name="buy", aliases=["شراء", "اشتري"], description="اشتري أداة روليت بـ X")
    @app_commands.describe(item="الأداة (حماية / درع / إنعاش / قنبلة)", quantity="الكمية")
    @commands.guild_only()
    async def buy(self, ctx: commands.Context, item: str, quantity: commands.Range[int, 1, 50] = 1) -> None:
        assert ctx.guild is not None and isinstance(ctx.author, discord.Member)
        key = find_item(item)
        if key is None:
            names = "، ".join(d["name"] for d in ITEMS.values())
            await ctx.send(f"❌ مفيش أداة بالاسم ده. المتاح: {names}", ephemeral=True)
            return
        ok, text = await self.buy_item(ctx.guild, ctx.author, key, quantity)
        await ctx.send(text, ephemeral=not ok)

    @buy.autocomplete("item")
    async def buy_autocomplete(self, interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
        return [
            app_commands.Choice(name=f"{d['emoji']} {d['name']} — {d['price']} X", value=d["name"])
            for d in ITEMS.values() if current in d["name"] or not current
        ]

    @commands.hybrid_command(name="order", aliases=["طلب"], description="اطلب منتج من الإدارة بـ X (بالرقم)")
    @app_commands.describe(product_id="رقم المنتج من /shop")
    @commands.guild_only()
    async def order(self, ctx: commands.Context, product_id: int) -> None:
        assert ctx.guild is not None and isinstance(ctx.author, discord.Member)
        ok, text = await self.buy_product(ctx.guild, ctx.author, product_id)
        await ctx.send(text, ephemeral=not ok)

    @commands.hybrid_command(name="inventory", aliases=["bag", "شنطة", "حقيبة"], description="شوف أدواتك")
    @app_commands.describe(member="العضو (الافتراضي: إنت)")
    @commands.guild_only()
    async def inventory(self, ctx: commands.Context, member: Optional[discord.Member] = None) -> None:
        assert ctx.guild is not None
        target = member or ctx.author
        inv = await self.db.get_inventory(ctx.guild.id, target.id)
        if not inv:
            await ctx.send(f"🎒 شنطة {target.mention} فاضية. جرّب `/shop`.", ephemeral=True)
            return
        lines = [f"{ITEMS[k]['emoji']} **{ITEMS[k]['name']}** × {q}" for k, q in inv.items() if k in ITEMS]
        await ctx.send(embed=discord.Embed(title="🎒 الشنطة", description="\n".join(lines), color=Colors.MAIN))

    @commands.hybrid_command(name="xsend", aliases=["ارسل_اكس", "تحويل_اكس"], description=f"ابعت {XNAME} لعضو تاني")
    @app_commands.describe(member="العضو", amount="الكمية")
    @commands.guild_only()
    async def xsend(self, ctx: commands.Context, member: discord.Member, amount: commands.Range[int, 1, 100_000]) -> None:
        assert ctx.guild is not None
        if member.bot or member.id == ctx.author.id:
            await ctx.send("❌ مينفعش تبعت للبوتات أو لنفسك.", ephemeral=True)
            return
        if not await self.db.try_spend_x(ctx.guild.id, ctx.author.id, amount):
            await ctx.send("❌ رصيدك مش كفاية.", ephemeral=True)
            return
        await self.db.add_x(ctx.guild.id, member.id, amount)
        await ctx.send(f"💸 {ctx.author.mention} بعت {fmt_x(amount)} إلى {member.mention}")

    # ------------------------------------------------------------ أوامر الإدارة (المالك + الرتب المحددة)
    @commands.hybrid_command(name="xmint", aliases=["xgive", "اصدار", "اطبع"], description=f"[مالك/رتب] اصدر {XNAME} جديد لنفسك أو لعضو")
    @app_commands.describe(amount="الكمية", member="العضو (الافتراضي: إنت)")
    @x_staff_check()
    @commands.guild_only()
    async def xmint(
        self, ctx: commands.Context, amount: commands.Range[int, 1, 1_000_000_000], member: Optional[discord.Member] = None
    ) -> None:
        assert ctx.guild is not None
        target = member or ctx.author
        bal = await self.db.add_x(ctx.guild.id, target.id, amount)
        await ctx.send(embed=discord.Embed(
            description=f"🏭 اتصدر {fmt_x(amount)} جديد لـ {target.mention}\nرصيده الآن: {fmt_x(bal)}",
            color=Colors.GOLD,
        ))

    @commands.hybrid_command(name="xtake", aliases=["خصم"], description=f"[مالك/رتب] اخصم {XNAME} من عضو مباشرة")
    @app_commands.describe(member="العضو", amount="الكمية")
    @x_staff_check()
    @commands.guild_only()
    async def xtake(self, ctx: commands.Context, member: discord.Member, amount: commands.Range[int, 1, 1_000_000_000]) -> None:
        assert ctx.guild is not None
        bal = await self.db.get_x(ctx.guild.id, member.id)
        take = min(bal, amount)
        if take and await self.db.try_spend_x(ctx.guild.id, member.id, take):
            await ctx.send(f"➖ اتخصم {fmt_x(take)} من {member.mention}")
        else:
            await ctx.send("⚠️ العضو معاهوش رصيد.", ephemeral=True)

    @commands.hybrid_command(name="xwithdraw", aliases=["سحب"], description=f"[مالك/رتب] اطلب سحب {XNAME} من عضو (بموافقته)")
    @app_commands.describe(member="العضو", amount="الكمية")
    @x_staff_check()
    @commands.guild_only()
    async def xwithdraw(self, ctx: commands.Context, member: discord.Member, amount: commands.Range[int, 1, 1_000_000_000]) -> None:
        assert ctx.guild is not None and isinstance(ctx.author, discord.Member)
        if member.bot or member.id == ctx.author.id:
            await ctx.send("❌ مينفعش تسحب من بوت أو من نفسك.", ephemeral=True)
            return
        bal = await self.db.get_x(ctx.guild.id, member.id)
        if bal < amount:
            await ctx.send(f"❌ رصيد {member.mention} {fmt_x(bal)} ومش كفاية.", ephemeral=True)
            return
        embed = discord.Embed(
            title="🏧 طلب سحب",
            description=f"{ctx.author.mention} بيطلب يسحب {fmt_x(amount)} من {member.mention}.\n"
                        "الخصم مش هيتنفذ إلا لو العضو داس **موافقة** (المهلة 5 دقايق).",
            color=Colors.GOLD,
        )
        view = WithdrawView(self, ctx.author, member, amount)
        view.message = await ctx.send(content=member.mention, embed=embed, view=view)

    @commands.hybrid_command(name="x-setup", description=f"[مالك/رتب] روم طلبات منتجات {XNAME}")
    @app_commands.describe(orders_channel="الروم اللي توصل فيه طلبات المنتجات")
    @x_staff_check()
    @commands.guild_only()
    async def x_setup(self, ctx: commands.Context, orders_channel: Optional[discord.TextChannel] = None) -> None:
        assert ctx.guild is not None
        if orders_channel:
            await self.db.set_setting(ctx.guild.id, "x_orders_channel", orders_channel.id)
        ch_id = await self.db.get_int(ctx.guild.id, "x_orders_channel")
        await ctx.send(embed=discord.Embed(
            title=f"⚙️ إعدادات {XNAME}",
            description=f"📥 روم الطلبات: {f'<#{ch_id}>' if ch_id else '— غير محدد'}",
            color=Colors.MAIN,
        ))

    @commands.hybrid_command(name="product-add", description="[إدارة] ضيف منتج (بوت مثلاً) يتباع بـ X")
    @app_commands.describe(name="اسم المنتج", price=f"السعر بـ {XNAME}", stock="المخزون (-1 = غير محدود)", description="وصف")
    @x_staff_check()
    @commands.guild_only()
    async def product_add(
        self, ctx: commands.Context, name: str, price: commands.Range[int, 1, 1_000_000],
        stock: commands.Range[int, -1, 100_000] = -1, *, description: str = "",
    ) -> None:
        assert ctx.guild is not None
        pid = await self.db.insert(
            "INSERT INTO x_products(guild_id, name, description, price, stock) VALUES(?,?,?,?,?)",
            (ctx.guild.id, name[:80], description[:200], price, stock),
        )
        await ctx.send(f"✅ اتضاف المنتج **{name}** برقم `#{pid}` بسعر {fmt_x(price)}.")

    @commands.hybrid_command(name="product-remove", description="[إدارة] شيل منتج من المتجر")
    @app_commands.describe(product_id="رقم المنتج")
    @x_staff_check()
    @commands.guild_only()
    async def product_remove(self, ctx: commands.Context, product_id: int) -> None:
        assert ctx.guild is not None
        n = await self.db.execute(
            "UPDATE x_products SET active=0 WHERE id=? AND guild_id=? AND active=1", (product_id, ctx.guild.id)
        )
        await ctx.send("🗑️ اتشال المنتج." if n else "❌ مفيش منتج بالرقم ده.", ephemeral=not n)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(XShop(bot))
