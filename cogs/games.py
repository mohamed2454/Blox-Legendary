from __future__ import annotations

import asyncio
import random
from collections import Counter
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from utils.helpers import COIN, Colors, fmt_num
from utils.xcoin import ROULETTE_X_REWARD, XCOIN, fmt_x

REWARD = 200            # جايزة المسابقة
GUESS_REWARD = 100      # أساس جايزة التخمين (+50 عن كل محاولة متبقية)
ROULETTE_REWARD = 500
CHAIRS_REWARD = 500
MAFIA_REWARD = 400

# ============================================================== بيانات
TRIVIA = [
    ("إيه عاصمة مصر؟", ["القاهرة", "الإسكندرية", "الجيزة", "أسوان"], 0),
    ("إيه أكبر كوكب في المجموعة الشمسية؟", ["المشتري", "زحل", "الأرض", "نبتون"], 0),
    ("كام عدد قارات العالم؟", ["7", "5", "6", "8"], 0),
    ("إيه أطول نهر في أفريقيا؟", ["النيل", "الكونغو", "النيجر", "الزامبيزي"], 0),
    ("إيه أصغر دولة في العالم مساحةً؟", ["الفاتيكان", "موناكو", "مالطا", "سان مارينو"], 0),
    ("مين رسم لوحة الموناليزا؟", ["ليوناردو دا فينشي", "بيكاسو", "فان جوخ", "مايكل أنجلو"], 0),
    ("كام لاعب بيلعب من كل فريق في ملعب كرة القدم؟", ["11", "9", "10", "12"], 0),
    ("إيه أسرع حيوان بري؟", ["الفهد", "الأسد", "الحصان", "النمر"], 0),
    ("إيه أكبر محيط في العالم؟", ["الهادئ", "الأطلسي", "الهندي", "المتجمد الشمالي"], 0),
    ("إيه الرمز الكيميائي للذهب؟", ["Au", "Ag", "Gd", "Go"], 0),
    ("في أنهي سنة بدأت الحرب العالمية الأولى؟", ["1914", "1918", "1939", "1905"], 0),
    ("إيه عاصمة اليابان؟", ["طوكيو", "أوساكا", "كيوتو", "سيول"], 0),
    ("كام عدد أضلاع المسدس؟", ["6", "5", "7", "8"], 0),
    ("إيه الكوكب اللي بيتسمى الكوكب الأحمر؟", ["المريخ", "الزهرة", "عطارد", "أورانوس"], 0),
    ("إيه أكبر صحراء حارة في العالم؟", ["الصحراء الكبرى", "صحراء كالاهاري", "صحراء جوبي", "الربع الخالي"], 0),
    ("ناتج 12 × 12 يساوي كام؟", ["144", "124", "134", "156"], 0),
    ("العنصر اللي رمزه O هو؟", ["الأكسجين", "الذهب", "الأوزون", "الأوسميوم"], 0),
    ("مين مؤسس شركة مايكروسوفت؟", ["بيل جيتس", "ستيف جوبز", "إيلون ماسك", "مارك زوكربيرج"], 0),
    ("إيه أعلى قمة جبلية في العالم؟", ["إيفرست", "كي 2", "كليمنجارو", "مون بلان"], 0),
    ("إيه لغة البرمجة اللي اسمها زي نوع من الثعابين؟", ["Python", "Java", "Ruby", "Swift"], 0),
]

EIGHT_BALL = [
    "أكيد ✅", "من غير شك 💯", "آه طبعاً", "الأغلب آه 👍", "كده تمام",
    "مش متأكد، اسأل تاني 🤔", "الأحسن ما أقولكش دلوقتي", "مش قادر أتوقع",
    "لا 🚫", "متحلمش 😅", "الأغلب لأ", "مصادري بتقول لأ ❌",
]

SLOT_EMOJIS = ["🍒", "🍋", "🍇", "🔔", "💎", "7️⃣"]
SLOT_WEIGHTS = [30, 25, 20, 12, 8, 5]
SLOT_PAYOUT = {"🍒": 3, "🍋": 4, "🍇": 5, "🔔": 8, "💎": 12, "7️⃣": 25}

SUITS = ["♠️", "♥️", "♦️", "♣️"]
RANKS = ["A", "2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K"]


def hand_value(hand: list[tuple[str, str]]) -> int:
    total, aces = 0, 0
    for rank, _ in hand:
        if rank == "A":
            aces += 1
            total += 11
        elif rank in ("J", "Q", "K"):
            total += 10
        else:
            total += int(rank)
    while total > 21 and aces:
        total -= 10
        aces -= 1
    return total


def show_hand(hand: list[tuple[str, str]], hide_second: bool = False) -> str:
    if hide_second:
        return f"`{hand[0][0]}`{hand[0][1]} `?`"
    return " ".join(f"`{r}`{s}" for r, s in hand)


# ============================================================== حجر ورقة مقص
class RPSView(discord.ui.View):
    CHOICES = {"rock": ("🪨", "حجر"), "paper": ("📄", "ورقة"), "scissors": ("✂️", "مقص")}
    BEATS = {"rock": "scissors", "paper": "rock", "scissors": "paper"}

    def __init__(self, user: discord.abc.User):
        super().__init__(timeout=30)
        self.user = user

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user.id:
            await interaction.response.send_message("دي مش لعبتك! استخدم `/rps` بنفسك 😉", ephemeral=True)
            return False
        return True

    async def play(self, interaction: discord.Interaction, pick: str) -> None:
        bot_pick = random.choice(list(self.CHOICES))
        if pick == bot_pick:
            result, color = "🤝 تعادل!", Colors.WARN
        elif self.BEATS[pick] == bot_pick:
            result, color = "🎉 كسبت!", Colors.SUCCESS
        else:
            result, color = "😈 خسرت!", Colors.ERROR
        embed = discord.Embed(
            title=result,
            description=f"إنت: {self.CHOICES[pick][0]} **{self.CHOICES[pick][1]}**\n"
                        f"أنا: {self.CHOICES[bot_pick][0]} **{self.CHOICES[bot_pick][1]}**",
            color=color,
        )
        await interaction.response.edit_message(embed=embed, view=None)
        self.stop()

    @discord.ui.button(label="حجر", emoji="🪨", style=discord.ButtonStyle.secondary)
    async def rock(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self.play(interaction, "rock")

    @discord.ui.button(label="ورقة", emoji="📄", style=discord.ButtonStyle.secondary)
    async def paper(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self.play(interaction, "paper")

    @discord.ui.button(label="مقص", emoji="✂️", style=discord.ButtonStyle.secondary)
    async def scissors(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self.play(interaction, "scissors")

# ============================================================== إكس أو
class TTTButton(discord.ui.Button["TicTacToeView"]):
    def __init__(self, x: int, y: int):
        super().__init__(style=discord.ButtonStyle.secondary, label="​", row=y)
        self.x = x
        self.y = y

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        assert view is not None
        if interaction.user.id != view.players[view.turn].id:
            await interaction.response.send_message("مش دورك! ⏳", ephemeral=True)
            return
        self.label = "X" if view.turn == 0 else "O"
        self.style = discord.ButtonStyle.danger if view.turn == 0 else discord.ButtonStyle.success
        self.disabled = True
        view.board[self.y][self.x] = view.turn + 1

        winner = view.check()
        if winner is not None or all(c != 0 for row in view.board for c in row):
            for child in view.children:
                child.disabled = True  # type: ignore[union-attr]
            if winner is None:
                title, desc, color = "❌⭕ إكس أو", "🤝 تعادل!", Colors.WARN
            else:
                title, desc, color = "❌⭕ إكس أو", f"🏆 الفائز: {view.players[winner].mention}!", Colors.SUCCESS
            await interaction.response.edit_message(
                embed=discord.Embed(title=title, description=desc, color=color), view=view
            )
            view.stop()
            return

        view.turn = 1 - view.turn
        await interaction.response.edit_message(embed=view.turn_embed(), view=view)


class TicTacToeView(discord.ui.View):
    def __init__(self, players: list[discord.Member]):
        super().__init__(timeout=120)
        self.players = players
        self.turn = 0
        self.board = [[0] * 3 for _ in range(3)]
        self.message: Optional[discord.Message] = None
        for y in range(3):
            for x in range(3):
                self.add_item(TTTButton(x, y))

    def turn_embed(self) -> discord.Embed:
        mark = "❌" if self.turn == 0 else "⭕"
        return discord.Embed(
            title="❌⭕ إكس أو",
            description=f"{self.players[0].mention} ❌  ضد  {self.players[1].mention} ⭕\n\nدور: {mark} {self.players[self.turn].mention}",
            color=Colors.MAIN,
        )

    def check(self) -> Optional[int]:
        b = self.board
        lines = [list(r) for r in b] + [[b[r][c] for r in range(3)] for c in range(3)]
        lines.append([b[i][i] for i in range(3)])
        lines.append([b[i][2 - i] for i in range(3)])
        for line in lines:
            if line[0] != 0 and line[0] == line[1] == line[2]:
                return line[0] - 1
        return None

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id not in (p.id for p in self.players):
            await interaction.response.send_message("إنت مش لاعب في اللعبة دي 🙅", ephemeral=True)
            return False
        return True

    async def on_timeout(self) -> None:
        for child in self.children:
            child.disabled = True  # type: ignore[union-attr]
        if self.message:
            try:
                await self.message.edit(content="⌛ انتهى الوقت واللعبة اتلغت.", view=self)
            except discord.HTTPException:
                pass


# ============================================================== مسابقة معلومات
class TriviaButton(discord.ui.Button["TriviaView"]):
    def __init__(self, label: str, correct: bool):
        super().__init__(label=label, style=discord.ButtonStyle.primary)
        self.correct = correct

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        assert view is not None
        if view.winner is not None:
            await interaction.response.send_message("⌛ فيه حد جاوب خلاص.", ephemeral=True)
            return
        if interaction.user.id in view.failed:
            await interaction.response.send_message("جاوبت قبل كده وغلطت 😅", ephemeral=True)
            return
        if self.correct:
            view.winner = interaction.user  # type: ignore[assignment]
            await view.reveal(interaction)
        else:
            view.failed.add(interaction.user.id)
            await interaction.response.send_message("❌ إجابة غلط!", ephemeral=True)


class TriviaView(discord.ui.View):
    def __init__(self, bot: commands.Bot, guild_id: int, question: str, options: list[tuple[str, bool]]):
        super().__init__(timeout=25)
        self.bot = bot
        self.guild_id = guild_id
        self.question = question
        self.correct_text = next(text for text, ok in options if ok)
        self.winner: Optional[discord.abc.User] = None
        self.failed: set[int] = set()
        self.message: Optional[discord.Message] = None
        for text, ok in options:
            self.add_item(TriviaButton(text, ok))

    def _finish_buttons(self) -> None:
        for child in self.children:
            if isinstance(child, TriviaButton):
                child.disabled = True
                child.style = discord.ButtonStyle.success if child.correct else discord.ButtonStyle.secondary

    async def reveal(self, interaction: discord.Interaction) -> None:
        assert self.winner is not None
        bal = await self.bot.db.add_balance(self.guild_id, self.winner.id, REWARD)  # type: ignore[attr-defined]
        self._finish_buttons()
        embed = discord.Embed(
            title="🧠 مسابقة المعلومات",
            description=f"**{self.question}**\n\n✅ الإجابة: **{self.correct_text}**\n"
                        f"🏆 أسرع إجابة صح: {self.winner.mention} (+{fmt_num(REWARD)} {COIN}) — رصيده {fmt_num(bal)}",
            color=Colors.SUCCESS,
        )
        await interaction.response.edit_message(embed=embed, view=self)
        self.stop()

    async def on_timeout(self) -> None:
        if self.winner is not None or self.message is None:
            return
        self._finish_buttons()
        embed = discord.Embed(
            title="🧠 مسابقة المعلومات",
            description=f"**{self.question}**\n\n⌛ الوقت خلص! الإجابة كانت: **{self.correct_text}**",
            color=Colors.GRAY,
        )
        try:
            await self.message.edit(embed=embed, view=self)
        except discord.HTTPException:
            pass


# ============================================================== بلاك جاك
class BlackjackView(discord.ui.View):
    def __init__(self, bot: commands.Bot, user: discord.abc.User, guild_id: int, bet: int, origin: discord.Interaction):
        super().__init__(timeout=120)
        self.bot = bot
        self.user = user
        self.guild_id = guild_id
        self.bet = bet
        self.origin = origin
        self.finished = False
        self.deck = [(r, s) for r in RANKS for s in SUITS]
        random.shuffle(self.deck)
        self.player = [self.deck.pop(), self.deck.pop()]
        self.dealer = [self.deck.pop(), self.deck.pop()]

    def make_embed(self, hide_second: bool = True, text: str = "", color: int = Colors.MAIN) -> discord.Embed:
        embed = discord.Embed(title="🃏 بلاك جاك", description=text or None, color=color)
        embed.add_field(name=f"إيدك ({hand_value(self.player)})", value=show_hand(self.player), inline=False)
        shown = "+؟" if hide_second else ""
        value = hand_value(self.dealer[:1]) if hide_second else hand_value(self.dealer)
        embed.add_field(
            name=f"إيد الديلر ({value}{shown})",
            value=show_hand(self.dealer, hide_second=hide_second),
            inline=False,
        )
        embed.set_footer(text=f"الرهان: {fmt_num(self.bet)} 🪙")
        return embed

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user.id:
            await interaction.response.send_message("دي مش لعبتك! 🙅", ephemeral=True)
            return False
        return True

    async def finish(self, result: str, interaction: Optional[discord.Interaction] = None) -> None:
        if self.finished:
            return
        self.finished = True
        self.stop()
        payout = {"blackjack": int(self.bet * 2.5), "win": self.bet * 2, "push": self.bet}.get(result, 0)
        bal = await self.bot.db.add_balance(self.guild_id, self.user.id, payout)  # type: ignore[attr-defined]
        if result == "blackjack":
            text, color = f"🎰 **بلاك جاك!** كسبت **{fmt_num(payout - self.bet)}** {COIN}", Colors.GOLD
        elif result == "win":
            text, color = f"🎉 **كسبت!** ربحت **{fmt_num(self.bet)}** {COIN}", Colors.SUCCESS
        elif result == "push":
            text, color = "🤝 **تعادل!** رجعتلك فلوسك.", Colors.WARN
        elif result == "bust":
            text, color = f"💥 **عدّيت 21!** خسرت **{fmt_num(self.bet)}** {COIN}", Colors.ERROR
        else:
            text, color = f"😈 **خسرت!** راحت منك **{fmt_num(self.bet)}** {COIN}", Colors.ERROR
        embed = self.make_embed(hide_second=False, text=f"{text}\nرصيدك: **{fmt_num(bal)}** {COIN}", color=color)
        try:
            if interaction is not None and not interaction.response.is_done():
                await interaction.response.edit_message(embed=embed, view=None)
            else:
                await self.origin.edit_original_response(embed=embed, view=None)
        except discord.HTTPException:
            pass

    async def stand(self, interaction: Optional[discord.Interaction] = None) -> None:
        while hand_value(self.dealer) < 17:
            self.dealer.append(self.deck.pop())
        p, d = hand_value(self.player), hand_value(self.dealer)
        if d > 21 or p > d:
            result = "win"
        elif p == d:
            result = "push"
        else:
            result = "lose"
        await self.finish(result, interaction)

    @discord.ui.button(label="اسحب كارت", emoji="🃏", style=discord.ButtonStyle.primary)
    async def hit(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        self.player.append(self.deck.pop())
        value = hand_value(self.player)
        if value > 21:
            await self.finish("bust", interaction)
        elif value == 21:
            await self.stand(interaction)
        else:
            await interaction.response.edit_message(embed=self.make_embed(), view=self)

    @discord.ui.button(label="وقّف", emoji="✋", style=discord.ButtonStyle.success)
    async def stand_btn(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self.stand(interaction)

    async def on_timeout(self) -> None:
        if not self.finished:
            await self.stand(None)


# ============================================================== لوبي الألعاب الجماعية
class PartyLobbyView(discord.ui.View):
    def __init__(self, host: discord.Member, title: str, emoji: str, min_players: int, max_players: int, wait_seconds: int):
        super().__init__(timeout=wait_seconds + 30)
        self.host = host
        self.title = title
        self.emoji = emoji
        self.min_players = min_players
        self.max_players = max_players
        self.wait_seconds = wait_seconds
        self.players: list[discord.Member] = [host]
        self.start_event = asyncio.Event()
        self.cancelled = False
        self.closed = False

    def make_embed(self) -> discord.Embed:
        names = "\n".join(f"{i}. {p.mention}" for i, p in enumerate(self.players, 1)) or "مفيش لاعبين"
        embed = discord.Embed(
            title=f"{self.emoji} {self.title}",
            description=f"اضغط **انضم** عشان تدخل اللعبة! (الحد الأدنى: **{self.min_players}** • الأقصى: **{self.max_players}**)"
                        f"\n\n👥 **المشتركين ({len(self.players)}/{self.max_players}):**\n{names}",
            color=Colors.MAIN,
        )
        embed.set_footer(text=f"المستضيف: {self.host.display_name}")
        return embed

    @discord.ui.button(label="انضم", emoji="✅", style=discord.ButtonStyle.success)
    async def join(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if self.closed:
            await interaction.response.send_message("⌛ التسجيل اتقفل.", ephemeral=True)
            return
        if any(p.id == interaction.user.id for p in self.players):
            await interaction.response.send_message("✅ إنت مشترك بالفعل! (لو عايز تخرج اضغط انسحاب)", ephemeral=True)
            return
        if len(self.players) >= self.max_players:
            await interaction.response.send_message("⚠️ اللعبة اكتملت!", ephemeral=True)
            return
        if isinstance(interaction.user, discord.Member):
            self.players.append(interaction.user)
        await interaction.response.edit_message(embed=self.make_embed(), view=self)

    @discord.ui.button(label="انسحاب", emoji="🚪", style=discord.ButtonStyle.secondary)
    async def leave(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if self.closed:
            await interaction.response.send_message("⌛ التسجيل اتقفل.", ephemeral=True)
            return
        before = len(self.players)
        self.players = [p for p in self.players if p.id != interaction.user.id]
        if len(self.players) == before:
            await interaction.response.send_message("⚠️ إنت مش مشترك أصلاً.", ephemeral=True)
            return
        await interaction.response.edit_message(embed=self.make_embed(), view=self)

    @discord.ui.button(label="ابدأ الآن", emoji="🚀", style=discord.ButtonStyle.primary)
    async def start_now(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if interaction.user.id != self.host.id:
            await interaction.response.send_message("🚫 المستضيف بس اللي يقدر يبدأ بدري.", ephemeral=True)
            return
        if len(self.players) < self.min_players:
            await interaction.response.send_message(f"⚠️ لازم على الأقل **{self.min_players}** لاعبين عشان تبدأ.", ephemeral=True)
            return
        self.closed = True
        embed = self.make_embed()
        embed.description = "🚀 اللعبة بتبدأ دلوقتي!"
        await interaction.response.edit_message(embed=embed, view=None)
        self.start_event.set()
        self.stop()

    @discord.ui.button(label="إلغاء", emoji="❌", style=discord.ButtonStyle.danger)
    async def cancel(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if interaction.user.id != self.host.id:
            await interaction.response.send_message("🚫 المستضيف بس اللي يقدر يلغي.", ephemeral=True)
            return
        self.cancelled = True
        self.closed = True
        embed = self.make_embed()
        embed.description = "❌ تم إلغاء اللعبة."
        await interaction.response.edit_message(embed=embed, view=None)
        self.start_event.set()
        self.stop()


# ============================================================== الكراسي الموسيقية
class ChairButton(discord.ui.Button["ChairsRoundView"]):
    def __init__(self, index: int):
        super().__init__(label=f"كرسي {index}", emoji="🪑", style=discord.ButtonStyle.primary)

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        assert view is not None
        async with view.lock:
            uid = interaction.user.id
            if uid not in view.alive_ids:
                await interaction.response.send_message("👀 إنت مش في الجولة دي (بتتفرج بس).", ephemeral=True)
                return
            if self.disabled or view.finished:
                await interaction.response.send_message("💨 الكرسي ده اتاخد خلاص!", ephemeral=True)
                return
            if uid in view.seated_ids:
                await interaction.response.send_message("✅ إنت قاعد على كرسي بالفعل!", ephemeral=True)
                return
            view.seated_ids.add(uid)
            view.seated.append(interaction.user)  # type: ignore[arg-type]
            self.disabled = True
            self.style = discord.ButtonStyle.success
            self.label = interaction.user.display_name[:70]
            if len(view.seated_ids) >= view.chairs_count:
                view.finished = True
                for child in view.children:
                    child.disabled = True  # type: ignore[union-attr]
                view.done_event.set()
            await interaction.response.edit_message(view=view)
            if view.finished:
                view.stop()


class ChairsRoundView(discord.ui.View):
    def __init__(self, alive_ids: set[int], chairs_count: int):
        super().__init__(timeout=14)
        self.alive_ids = alive_ids
        self.chairs_count = chairs_count
        self.seated: list[discord.abc.User] = []
        self.seated_ids: set[int] = set()
        self.finished = False
        self.lock = asyncio.Lock()
        self.done_event = asyncio.Event()
        for i in range(1, chairs_count + 1):
            self.add_item(ChairButton(i))


# ============================================================== المافيا
ROLE_LABELS = {"mafia": "🔪 مافيا", "doctor": "💉 دكتور", "detective": "🔍 محقق", "citizen": "👤 مواطن"}


class MafiaState:
    def __init__(self, players: list[discord.Member]):
        self.players = {p.id: p for p in players}
        ids = list(self.players)
        random.shuffle(ids)
        mafia_count = max(1, len(ids) // 4)
        self.roles: dict[int, str] = {}
        for i, uid in enumerate(ids):
            if i < mafia_count:
                self.roles[uid] = "mafia"
            elif i == mafia_count:
                self.roles[uid] = "doctor"
            elif i == mafia_count + 1:
                self.roles[uid] = "detective"
            else:
                self.roles[uid] = "citizen"
        self.alive: set[int] = set(ids)
        self.mafia_votes: dict[int, int] = {}
        self.doctor_target: Optional[int] = None
        self.detective_checked: set[int] = set()
        self.night_acted: set[int] = set()
        self.night_done = asyncio.Event()
        self.day_votes: dict[int, str] = {}
        self.vote_done = asyncio.Event()

    def is_alive(self, uid: int) -> bool:
        return uid in self.alive

    def alive_role_ids(self, role: str) -> list[int]:
        return [uid for uid in self.alive if self.roles.get(uid) == role]

    def needed_night_actors(self) -> set[int]:
        return {uid for uid in self.alive if self.roles.get(uid) in ("mafia", "doctor", "detective")}

    def check_night_complete(self) -> None:
        if self.needed_night_actors().issubset(self.night_acted):
            self.night_done.set()

    def winner(self) -> Optional[str]:
        mafia = len(self.alive_role_ids("mafia"))
        others = len(self.alive) - mafia
        if mafia == 0:
            return "town"
        if mafia >= others:
            return "mafia"
        return None


def role_info_text(state: MafiaState, uid: int) -> str:
    role = state.roles.get(uid)
    if role is None:
        return "👀 إنت مش مشترك في اللعبة دي."
    status = "🟢 على قيد الحياة" if state.is_alive(uid) else "💀 ميت"
    label = ROLE_LABELS[role]
    if role == "mafia":
        mates = [state.players[m].mention for m in state.roles if state.roles[m] == "mafia" and m != uid]
        extra = ("\n🤝 زمايلك في المافيا: " + ", ".join(mates)) if mates else ""
        return f"دورك: **{label}** ({status})\nكل ليلة بتختار ضحية تقتلها.{extra}"
    if role == "doctor":
        return f"دورك: **{label}** ({status})\nكل ليلة تقدر تحمي لاعب واحد من القتل (حتى نفسك)."
    if role == "detective":
        return f"دورك: **{label}** ({status})\nكل ليلة تقدر تفحص لاعب وتعرف هو مافيا ولا لأ."
    return f"دورك: **{label}** ({status})\nركز في النقاش وصوّت لطرد المافيا في النهار!"


class NightTargetSelect(discord.ui.Select):
    def __init__(self, role: str, state: MafiaState):
        options = []
        for uid in state.alive:
            if role == "mafia" and state.roles[uid] == "mafia":
                continue
            options.append(discord.SelectOption(label=state.players[uid].display_name[:100], value=str(uid)))
        super().__init__(placeholder="اختار الهدف...", options=options[:25])
        self.role = role
        self.state = state

    async def callback(self, interaction: discord.Interaction) -> None:
        state, uid = self.state, interaction.user.id
        if not state.is_alive(uid):
            await interaction.response.edit_message(content="💀 إنت خرجت من اللعبة.", view=None)
            return
        target = int(self.values[0])
        role = state.roles.get(uid)
        if role == "mafia":
            state.mafia_votes[uid] = target
            state.night_acted.add(uid)
            msg = f"🔪 اخترت تصفية <@{target}>."
        elif role == "doctor":
            state.doctor_target = target
            state.night_acted.add(uid)
            msg = f"💉 اخترت حماية <@{target}> الليلة."
        elif role == "detective":
            if uid in state.detective_checked:
                await interaction.response.edit_message(content="⚠️ حققت بالفعل الليلة دي، استنى الليلة الجاية.", view=None)
                return
            state.detective_checked.add(uid)
            state.night_acted.add(uid)
            is_mafia = state.roles.get(target) == "mafia"
            msg = f"🔍 نتيجة التحقيق: <@{target}> " + ("**من المافيا!** 🔪" if is_mafia else "**بريء** ✅")
        else:
            msg = "😴 مفيش دور ليك بالليل."
        await interaction.response.edit_message(content=msg, view=None)
        state.check_night_complete()


class _RoleCheckMixin:
    state: MafiaState

    async def _show_role(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_message(role_info_text(self.state, interaction.user.id), ephemeral=True)


class NightActionView(_RoleCheckMixin, discord.ui.View):
    def __init__(self, state: MafiaState):
        super().__init__(timeout=45)
        self.state = state

    @discord.ui.button(label="اعرف دورك", emoji="🎭", style=discord.ButtonStyle.secondary)
    async def check_role(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self._show_role(interaction)

    @discord.ui.button(label="تنفيذ دورك الليلي", emoji="🌙", style=discord.ButtonStyle.primary)
    async def act(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        state, uid = self.state, interaction.user.id
        if not state.is_alive(uid):
            await interaction.response.send_message("💀 إنت بره اللعبة أو ميت.", ephemeral=True)
            return
        role = state.roles.get(uid)
        if role == "citizen":
            await interaction.response.send_message("😴 إنت مواطن، مفيش دور بالليل.. استنى الصبح!", ephemeral=True)
            return
        if role == "detective" and uid in state.detective_checked:
            await interaction.response.send_message("🔍 حققت الليلة دي بالفعل!", ephemeral=True)
            return
        view = discord.ui.View(timeout=30)
        view.add_item(NightTargetSelect(role or "citizen", state))
        await interaction.response.send_message("اختار الشخص:", view=view, ephemeral=True)


class DayVoteSelect(discord.ui.Select):
    def __init__(self, state: MafiaState):
        options = [discord.SelectOption(label="تخطي التصويت", emoji="⏭️", value="skip")]
        for uid in list(state.alive)[:24]:
            options.append(discord.SelectOption(label=state.players[uid].display_name[:100], emoji="👤", value=str(uid)))
        super().__init__(placeholder="صوّت لطرد شخص...", options=options)
        self.state = state

    async def callback(self, interaction: discord.Interaction) -> None:
        state, uid = self.state, interaction.user.id
        if not state.is_alive(uid):
            await interaction.response.edit_message(content="💀 إنت مش من الأحياء.", view=None)
            return
        choice = self.values[0]
        state.day_votes[uid] = choice
        msg = "⏭️ صوّت بتخطي الطرد." if choice == "skip" else f"🗳️ صوّت لطرد <@{choice}>."
        await interaction.response.edit_message(content=msg, view=None)
        if len(state.day_votes) >= len(state.alive):
            state.vote_done.set()


class DayVoteView(_RoleCheckMixin, discord.ui.View):
    def __init__(self, state: MafiaState):
        super().__init__(timeout=40)
        self.state = state

    @discord.ui.button(label="صوّت للطرد", emoji="🗳️", style=discord.ButtonStyle.danger)
    async def vote(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if not self.state.is_alive(interaction.user.id):
            await interaction.response.send_message("💀 الموتى والمتفرجين مش بيصوتوا.", ephemeral=True)
            return
        view = discord.ui.View(timeout=30)
        view.add_item(DayVoteSelect(self.state))
        await interaction.response.send_message("اختار تصويتك:", view=view, ephemeral=True)

    @discord.ui.button(label="اعرف دورك", emoji="🎭", style=discord.ButtonStyle.secondary)
    async def check_role(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self._show_role(interaction)


# ============================================================== الكوج
# ============================================================== أدوات الروليت (X)
class RouletteState:
    """حالة لعبة الروليت الحالية (اللاعبين الأحياء + أدواتهم + القنبلة المرمية في الجولة)."""

    def __init__(self, db, guild_id: int, inv: dict[int, dict[str, int]]):
        self.db = db
        self.guild_id = guild_id
        self.inv = inv
        self.alive: list[discord.Member] = []
        self.bomb_target: Optional[discord.Member] = None
        self.bomber: Optional[discord.Member] = None
        self.bomb_busy = False


class BombTargetSelect(discord.ui.Select):
    def __init__(self, state: RouletteState, user: discord.abc.User):
        options = [
            discord.SelectOption(label=m.display_name[:90], value=str(m.id))
            for m in state.alive if m.id != user.id
        ][:25]
        super().__init__(placeholder="اختار الضحية 💣", options=options)
        self.state = state
        self.user = user

    async def callback(self, interaction: discord.Interaction) -> None:
        st = self.state
        if st.bomb_target is not None or st.bomb_busy:
            await interaction.response.edit_message(content="⚠️ حد سبقك وفجّر قنبلة في الجولة دي.", view=None)
            return
        target = next((m for m in st.alive if m.id == int(self.values[0])), None)
        if target is None:
            await interaction.response.edit_message(content="⚠️ الهدف ده خرج من اللعبة.", view=None)
            return
        st.bomb_busy = True
        if not await st.db.use_item(st.guild_id, self.user.id, "bomb"):
            st.bomb_busy = False
            await interaction.response.edit_message(content="❌ معكش قنبلة.", view=None)
            return
        mine = st.inv.setdefault(self.user.id, {})
        mine["bomb"] = max(0, mine.get("bomb", 0) - 1)
        st.bomb_target = target
        st.bomber = interaction.user  # type: ignore[assignment]
        await interaction.response.edit_message(content=f"💣 رميت قنبلة على **{target.display_name}**! استنى النتيجة…", view=None)


class BombView(discord.ui.View):
    def __init__(self, state: RouletteState, timeout: float):
        super().__init__(timeout=timeout)
        self.state = state

    @discord.ui.button(label="قنبلة", emoji="💣", style=discord.ButtonStyle.danger)
    async def bomb(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        st = self.state
        uid = interaction.user.id
        if not any(m.id == uid for m in st.alive):
            await interaction.response.send_message("إنت مش في اللعبة دلوقتي.", ephemeral=True)
            return
        if st.inv.get(uid, {}).get("bomb", 0) <= 0:
            await interaction.response.send_message("معكش قنبلة 💣 — اشتري من `/shop` بـ X.", ephemeral=True)
            return
        if st.bomb_target is not None or st.bomb_busy:
            await interaction.response.send_message("⚠️ في قنبلة اتستخدمت الجولة دي بالفعل.", ephemeral=True)
            return
        view = discord.ui.View(timeout=30)
        view.add_item(BombTargetSelect(st, interaction.user))
        await interaction.response.send_message("اختار هدفك:", view=view, ephemeral=True)


class Games(commands.Cog):
    """ألعاب: روليت، مافيا، كراسي، حجر ورقة مقص، إكس أو، مسابقة معلومات، تخمين، سلوتس، بلاك جاك، وغيرها."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.active_guess: set[tuple[int, int]] = set()
        self.active_party_games: set[int] = set()

    # ------------------------------------------------------------ مساعدات
    async def _spend_bet(self, interaction: discord.Interaction, bet: int) -> bool:
        assert interaction.guild is not None
        db = self.bot.db  # type: ignore[attr-defined]
        if await db.try_spend(interaction.guild.id, interaction.user.id, bet):
            return True
        bal = await db.get_balance(interaction.guild.id, interaction.user.id)
        await interaction.response.send_message(
            f"❌ رصيدك **{fmt_num(bal)}** {COIN} ومش كفاية للرهان ده. استخدم `/daily` أو `/work`.",
            ephemeral=True,
        )
        return False

    async def _run_lobby(
        self,
        interaction: discord.Interaction,
        title: str,
        emoji: str,
        min_players: int,
        max_players: int,
        wait_seconds: int = 30,
    ) -> Optional[list[discord.Member]]:
        assert isinstance(interaction.user, discord.Member)
        view = PartyLobbyView(interaction.user, title, emoji, min_players, max_players, wait_seconds)
        await interaction.response.send_message(embed=view.make_embed(), view=view)
        msg = await interaction.original_response()
        try:
            await asyncio.wait_for(view.start_event.wait(), timeout=wait_seconds)
        except asyncio.TimeoutError:
            pass
        view.closed = True
        view.stop()
        if view.cancelled or len(view.players) < min_players:
            embed = view.make_embed()
            embed.description = (
                "❌ تم إلغاء اللعبة." if view.cancelled
                else f"😢 اللعبة اتلغت — مفيش لاعبين كفاية (لازم {min_players} على الأقل)."
            )
            try:
                await msg.edit(embed=embed, view=None)
            except discord.HTTPException:
                pass
            return None
        embed = view.make_embed()
        embed.description = "🚀 اكتمل الوقت وبدأت اللعبة!"
        try:
            await msg.edit(embed=embed, view=None)
        except discord.HTTPException:
            pass
        return list(view.players)

    def _busy(self, interaction: discord.Interaction) -> bool:
        return interaction.channel is not None and interaction.channel.id in self.active_party_games

    # ------------------------------------------------------------ روليت
    @app_commands.command(name="roulette", description="لعبة الروليت الجماعية — آخر لاعب يتبقى يكسب (بأدوات X)")
    @app_commands.guild_only()
    async def roulette(self, interaction: discord.Interaction) -> None:
        assert interaction.guild is not None and interaction.channel is not None
        if self._busy(interaction):
            await interaction.response.send_message("⚠️ في لعبة جماعية شغالة في الروم ده دلوقتي.", ephemeral=True)
            return
        cid = interaction.channel.id
        self.active_party_games.add(cid)
        try:
            players = await self._run_lobby(interaction, "روليت الإقصاء", "🎡", 2, 15)
            if not players:
                return
            db = self.bot.db  # type: ignore[attr-defined]
            gid = interaction.guild.id
            channel = interaction.channel

            # أدوات اللاعبين (سرّية لحد ما تتستخدم)
            inv: dict[int, dict[str, int]] = {}
            for p in players:
                inv[p.id] = await db.get_inventory(gid, p.id)
            armored: set[int] = set()
            for p in players:
                if inv[p.id].get("armor", 0) > 0 and await db.use_item(gid, p.id, "armor"):
                    inv[p.id]["armor"] -= 1
                    armored.add(p.id)

            state = RouletteState(db, gid, inv)
            state.alive = list(players)
            alive = state.alive
            pending: list[discord.Member] = []   # اللاعبين اللي هيرجعوا بالإنعاش
            hint = f"{XCOIN} اشتري حماية / درع / إنعاش / قنبلة بـ X من /shop"
            round_no = 1

            while True:
                if pending:
                    alive.extend(pending)
                    embed = discord.Embed(
                        title="💖 إنعاش!",
                        description="رجعوا للعبة: " + " • ".join(p.mention for p in pending),
                        color=Colors.SUCCESS,
                    )
                    await channel.send(embed=embed)  # type: ignore[union-attr]
                    pending = []
                if len(alive) <= 1:
                    break

                state.bomb_target = None
                state.bomber = None
                state.bomb_busy = False
                if any(inv[m.id].get("bomb", 0) > 0 for m in alive):
                    view = BombView(state, 8)
                    embed = discord.Embed(
                        title=f"🎡 الجولة {round_no}",
                        description="العجلة بتلف… 💣 اللي معاه **قنبلة** قدامه 8 ثواني يستخدمها!",
                        color=Colors.PINK,
                    )
                    msg = await channel.send(embed=embed, view=view)  # type: ignore[union-attr]
                    await asyncio.sleep(8)
                    view.stop()
                    try:
                        await msg.edit(view=None)
                    except discord.HTTPException:
                        pass
                else:
                    await asyncio.sleep(3)

                by_bomb = state.bomb_target is not None and state.bomb_target in alive
                if by_bomb:
                    victim = state.bomb_target
                    assert victim is not None and state.bomber is not None
                    cause = f"💣 {state.bomber.mention} فجّر قنبلة على {victim.mention}"
                else:
                    weights = [0.5 if m.id in armored else 1.0 for m in alive]
                    victim = random.choices(alive, weights=weights, k=1)[0]
                    cause = f"🎡 العجلة وقفت على {victim.mention}"

                # 🛡️ حماية
                if inv[victim.id].get("shield", 0) > 0 and await db.use_item(gid, victim.id, "shield"):
                    inv[victim.id]["shield"] -= 1
                    embed = discord.Embed(
                        title=f"🛡️ الجولة {round_no}",
                        description=f"{cause}\n🛡️ بس معاه **حماية** وصدّت الضربة! محدش خرج الجولة دي.",
                        color=Colors.GOLD,
                    )
                    embed.set_thumbnail(url=victim.display_avatar.url)
                    embed.set_footer(text=hint)
                    await channel.send(embed=embed)  # type: ignore[union-attr]
                    round_no += 1
                    continue

                alive.remove(victim)
                extra = ""
                # 💖 إنعاش
                if inv[victim.id].get("revive", 0) > 0 and await db.use_item(gid, victim.id, "revive"):
                    inv[victim.id]["revive"] -= 1
                    pending.append(victim)
                    extra = "\n💖 استخدم **إنعاش** — هيرجع في الجولة الجاية!"
                embed = discord.Embed(
                    title=f"🎡 الجولة {round_no}",
                    description=f"{cause} وخرج من اللعبة!{extra}\n\n"
                                f"👥 **الباقين ({len(alive)}):**\n" + " • ".join(p.mention for p in alive),
                    color=Colors.PINK,
                )
                embed.set_thumbnail(url=victim.display_avatar.url)
                embed.set_footer(text=hint)
                await channel.send(embed=embed)  # type: ignore[union-attr]
                round_no += 1

            winner = alive[0]
            bal = await db.add_balance(gid, winner.id, ROULETTE_REWARD)
            xbal = await db.add_x(gid, winner.id, ROULETTE_X_REWARD)
            embed = discord.Embed(
                title="🏆 فائز الروليت!",
                description=f"🎊 الفائز النهائي: {winner.mention}!\n"
                            f"💰 كسب **{fmt_num(ROULETTE_REWARD)}** {COIN} (رصيده الآن {fmt_num(bal)})\n"
                            f"{XCOIN} وكسب {fmt_x(ROULETTE_X_REWARD)} (رصيده الآن {fmt_x(xbal)})",
                color=Colors.GOLD,
            )
            embed.set_thumbnail(url=winner.display_avatar.url)
            await channel.send(embed=embed)  # type: ignore[union-attr]
        finally:
            self.active_party_games.discard(cid)

    # ------------------------------------------------------------ كراسي
    @app_commands.command(name="chairs", description="لعبة الكراسي الموسيقية — الحق اقعد قبل ما الكراسي تخلص!")
    @app_commands.guild_only()
    async def chairs(self, interaction: discord.Interaction) -> None:
        assert interaction.guild is not None and interaction.channel is not None
        if self._busy(interaction):
            await interaction.response.send_message("⚠️ في لعبة جماعية شغالة في الروم ده دلوقتي.", ephemeral=True)
            return
        cid = interaction.channel.id
        self.active_party_games.add(cid)
        try:
            players = await self._run_lobby(interaction, "الكراسي الموسيقية", "🪑", 3, 10)
            if not players:
                return
            channel = interaction.channel
            alive = list(players)
            round_no = 1
            while len(alive) > 1:
                chairs = len(alive) - 1
                await channel.send(  # type: ignore[union-attr]
                    embed=discord.Embed(
                        title=f"🎵 الجولة {round_no} — استعدوا!",
                        description=f"عدد اللاعبين: **{len(alive)}** • عدد الكراسي: **{chairs}**\n🎶 الموسيقى شغالة...",
                        color=Colors.MAIN,
                    )
                )
                await asyncio.sleep(random.uniform(3, 7))
                view = ChairsRoundView({p.id for p in alive}, chairs)
                msg = await channel.send(  # type: ignore[union-attr]
                    embed=discord.Embed(
                        title=f"🪑 الجولة {round_no} — الموسيقى وقفت! اقعد بسرعة!",
                        description="اضغط على أي كرسي فاضي! معاك **12 ثانية**.",
                        color=Colors.WARN,
                    ),
                    view=view,
                )
                try:
                    await asyncio.wait_for(view.done_event.wait(), timeout=12)
                except asyncio.TimeoutError:
                    pass
                async with view.lock:
                    view.finished = True
                    for child in view.children:
                        child.disabled = True  # type: ignore[union-attr]
                view.stop()
                try:
                    await msg.edit(view=view)
                except discord.HTTPException:
                    pass

                out = [p for p in alive if p.id not in view.seated_ids]
                alive = [p for p in alive if p.id in view.seated_ids]
                if not alive:  # محدش قعد: نرجع أي واحد عشوائي كفائز
                    alive = [random.choice(out)]
                    out = [p for p in out if p.id != alive[0].id]
                if len(alive) > 1 or out:
                    embed = discord.Embed(
                        title=f"🪑 نتيجة الجولة {round_no}",
                        description=("💔 خرج: " + "، ".join(p.mention for p in out) if out else "")
                                    + f"\n\n👥 **المتأهلين ({len(alive)}):** " + " • ".join(p.mention for p in alive),
                        color=Colors.GOLD,
                    )
                    await channel.send(embed=embed)  # type: ignore[union-attr]
                round_no += 1
                await asyncio.sleep(2)

            winner = alive[0]
            bal = await self.bot.db.add_balance(interaction.guild.id, winner.id, CHAIRS_REWARD)  # type: ignore[attr-defined]
            embed = discord.Embed(
                title="🏆 بطل الكراسي الموسيقية!",
                description=f"🎊 الفائز: {winner.mention}\n💰 كسب **{fmt_num(CHAIRS_REWARD)}** {COIN} (رصيده الآن {fmt_num(bal)})",
                color=Colors.GOLD,
            )
            embed.set_thumbnail(url=winner.display_avatar.url)
            await channel.send(embed=embed)  # type: ignore[union-attr]
        finally:
            self.active_party_games.discard(cid)

    # ------------------------------------------------------------ مافيا
    @app_commands.command(name="mafia", description="لعبة المافيا — مافيا ودكتور ومحقق ومواطنين")
    @app_commands.guild_only()
    async def mafia(self, interaction: discord.Interaction) -> None:
        assert interaction.guild is not None and interaction.channel is not None
        if self._busy(interaction):
            await interaction.response.send_message("⚠️ في لعبة جماعية شغالة في الروم ده دلوقتي.", ephemeral=True)
            return
        cid = interaction.channel.id
        self.active_party_games.add(cid)
        try:
            players = await self._run_lobby(interaction, "لعبة المافيا", "🕵️", 4, 12, wait_seconds=45)
            if not players:
                return
            channel = interaction.channel
            state = MafiaState(players)
            n_mafia = len(state.alive_role_ids("mafia"))
            n_citizens = len(players) - n_mafia - 2
            await channel.send(  # type: ignore[union-attr]
                embed=discord.Embed(
                    title="🕵️ بدأت لعبة المافيا!",
                    description=f"تم توزيع الأدوار سراً على **{len(players)}** لاعبين:\n"
                                f"• 🔪 المافيا: **{n_mafia}**\n• 💉 الدكتور: **1**\n• 🔍 المحقق: **1**\n"
                                f"• 👤 المواطنين: **{n_citizens}**\n\n"
                                "اضغط **اعرف دورك** في أي رسالة عشان تشوف دورك في السر!\n\n"
                                + " • ".join(p.mention for p in players),
                    color=Colors.DARK,
                )
            )

            night = 1
            winner: Optional[str] = None
            while winner is None:
                # ---------------- الليل
                state.mafia_votes.clear()
                state.doctor_target = None
                state.detective_checked.clear()
                state.night_acted.clear()
                state.night_done.clear()
                night_view = NightActionView(state)
                await channel.send(  # type: ignore[union-attr]
                    embed=discord.Embed(
                        title=f"🌙 الليلة {night}",
                        description="المافيا والدكتور والمحقق: اضغط **تنفيذ دورك الليلي**.\nالباقي استنوا الصبح 😴 (45 ثانية)",
                        color=Colors.DARK,
                    ),
                    view=night_view,
                )
                try:
                    await asyncio.wait_for(state.night_done.wait(), timeout=45)
                except asyncio.TimeoutError:
                    pass
                night_view.stop()

                victim: Optional[int] = None
                if state.mafia_votes:
                    victim = Counter(state.mafia_votes.values()).most_common(1)[0][0]
                if victim is not None and victim == state.doctor_target:
                    text = "💉 المافيا حاولت تقتل حد امبارح، بس **الدكتور أنقذه** في الوقت المناسب!"
                elif victim is not None:
                    state.alive.discard(victim)
                    text = (f"💀 صحينا الصبح لقينا {state.players[victim].mention} مقتول! "
                            f"(دوره كان: **{ROLE_LABELS[state.roles[victim]]}**)")
                else:
                    text = "☀️ صباح هادئ.. محدش اتقتل الليلة اللي فاتت."
                await channel.send(embed=discord.Embed(title=f"☀️ صباح اليوم {night}", description=text, color=Colors.GOLD))  # type: ignore[union-attr]

                winner = state.winner()
                if winner:
                    break

                # ---------------- النهار
                state.day_votes.clear()
                state.vote_done.clear()
                day_view = DayVoteView(state)
                await channel.send(  # type: ignore[union-attr]
                    embed=discord.Embed(
                        title=f"🗳️ تصويت اليوم {night}",
                        description="اتناقشوا وصوّتوا على الشخص اللي شاكين فيه! (35 ثانية)\n\n"
                                    f"👥 **الأحياء ({len(state.alive)}):** "
                                    + " • ".join(state.players[u].mention for u in state.alive),
                        color=Colors.WARN,
                    ),
                    view=day_view,
                )
                try:
                    await asyncio.wait_for(state.vote_done.wait(), timeout=35)
                except asyncio.TimeoutError:
                    pass
                day_view.stop()

                tally = Counter(v for v in state.day_votes.values() if v != "skip")
                skips = sum(1 for v in state.day_votes.values() if v == "skip")
                if not state.day_votes:
                    msg = "🤷 محدش صوّت، مكملين لليل."
                else:
                    top = tally.most_common(2)
                    if not top or (len(top) > 1 and top[0][1] == top[1][1]) or top[0][1] <= skips:
                        msg = "⚖️ التصويت انتهى بدون طرد (تعادل أو تخطي)."
                    else:
                        out_id, votes = int(top[0][0]), top[0][1]
                        state.alive.discard(out_id)
                        msg = (f"⚖️ تم طرد {state.players[out_id].mention} بأغلبية **{votes}** صوت! "
                               f"(دوره كان: **{ROLE_LABELS[state.roles[out_id]]}**)")
                await channel.send(embed=discord.Embed(description=msg, color=Colors.ERROR))  # type: ignore[union-attr]
                winner = state.winner()
                night += 1

            # ---------------- النهاية
            winners = [
                state.players[u] for u in state.players
                if (state.roles[u] == "mafia") == (winner == "mafia")
            ]
            db = self.bot.db  # type: ignore[attr-defined]
            for p in winners:
                await db.add_balance(interaction.guild.id, p.id, MAFIA_REWARD)
            reveal = "\n".join(f"• {state.players[u].mention}: **{ROLE_LABELS[r]}**" for u, r in state.roles.items())
            title = "🔪 فازت المافيا!" if winner == "mafia" else "🎉 فاز المواطنين!"
            await channel.send(  # type: ignore[union-attr]
                embed=discord.Embed(
                    title=title,
                    description=f"💰 كل فايز كسب **{fmt_num(MAFIA_REWARD)}** {COIN}\n\n**الأدوار:**\n{reveal}",
                    color=Colors.ERROR if winner == "mafia" else Colors.SUCCESS,
                )
            )
        finally:
            self.active_party_games.discard(cid)

    # ------------------------------------------------------------ حجر ورقة مقص
    @app_commands.command(name="rps", description="حجر ورقة مقص ضد البوت")
    @app_commands.guild_only()
    async def rps(self, interaction: discord.Interaction) -> None:
        embed = discord.Embed(title="🪨📄✂️ حجر ورقة مقص", description="اختار حركتك!", color=Colors.MAIN)
        await interaction.response.send_message(embed=embed, view=RPSView(interaction.user))

    # ------------------------------------------------------------ إكس أو
    @app_commands.command(name="tictactoe", description="العب إكس أو ضد عضو تاني")
    @app_commands.describe(opponent="الخصم")
    @app_commands.guild_only()
    async def tictactoe(self, interaction: discord.Interaction, opponent: discord.Member) -> None:
        assert isinstance(interaction.user, discord.Member)
        if opponent.bot or opponent.id == interaction.user.id:
            await interaction.response.send_message("❌ اختار عضو حقيقي غيرك.", ephemeral=True)
            return
        view = TicTacToeView([interaction.user, opponent])
        await interaction.response.send_message(content=opponent.mention, embed=view.turn_embed(), view=view)
        view.message = await interaction.original_response()

    # ------------------------------------------------------------ مسابقة
    @app_commands.command(name="trivia", description="سؤال معلومات عامة — أسرع إجابة صح تكسب فلوس")
    @app_commands.guild_only()
    async def trivia(self, interaction: discord.Interaction) -> None:
        assert interaction.guild is not None
        question, answers, correct = random.choice(TRIVIA)
        options = [(a, i == correct) for i, a in enumerate(answers)]
        random.shuffle(options)
        view = TriviaView(self.bot, interaction.guild.id, question, options)
        embed = discord.Embed(
            title="🧠 مسابقة المعلومات",
            description=f"**{question}**\n\n⏱️ عندكم 25 ثانية — الفايز بياخد **{fmt_num(REWARD)}** {COIN}",
            color=Colors.MAIN,
        )
        await interaction.response.send_message(embed=embed, view=view)
        view.message = await interaction.original_response()

    # ------------------------------------------------------------ تخمين
    @app_commands.command(name="guess", description="خمّن الرقم من 1 لـ 100 (7 محاولات)")
    @app_commands.guild_only()
    async def guess(self, interaction: discord.Interaction) -> None:
        assert interaction.guild is not None and interaction.channel is not None
        key = (interaction.channel.id, interaction.user.id)
        if key in self.active_guess:
            await interaction.response.send_message("⚠️ عندك لعبة تخمين شغالة بالفعل.", ephemeral=True)
            return
        self.active_guess.add(key)
        attempts = 7
        number = random.randint(1, 100)
        user = interaction.user
        channel = interaction.channel
        try:
            await interaction.response.send_message(
                embed=discord.Embed(
                    title="🔢 لعبة التخمين",
                    description=f"{user.mention} أنا فكرت في رقم من **1 لـ 100**.\nاكتب تخمينك في الشات — عندك **{attempts}** محاولات!",
                    color=Colors.MAIN,
                )
            )

            def check(m: discord.Message) -> bool:
                return (
                    m.author.id == user.id
                    and m.channel.id == channel.id
                    and m.content.strip().isdigit()
                )

            while attempts > 0:
                try:
                    m = await self.bot.wait_for("message", check=check, timeout=30)
                except asyncio.TimeoutError:
                    await channel.send(f"⌛ {user.mention} الوقت خلص! الرقم كان **{number}**.")  # type: ignore[union-attr]
                    return
                guess = int(m.content.strip())
                attempts -= 1
                if guess == number:
                    reward = GUESS_REWARD + 50 * attempts
                    await self.bot.db.add_balance(interaction.guild.id, user.id, reward)  # type: ignore[attr-defined]
                    await m.reply(f"🎉 صح! الرقم هو **{number}** — كسبت **{fmt_num(reward)}** {COIN}")
                    return
                if attempts == 0:
                    break
                hint = "⬆️ الرقم **أكبر**" if guess < number else "⬇️ الرقم **أصغر**"
                await m.reply(f"{hint} — باقي **{attempts}** محاولات")
            await channel.send(f"😢 {user.mention} خسرت! الرقم كان **{number}**.")  # type: ignore[union-attr]
        finally:
            self.active_guess.discard(key)

    # ------------------------------------------------------------ سلوتس
    @app_commands.command(name="slots", description="لعبة السلوتس — ارهن وجرب حظك")
    @app_commands.describe(bet="مبلغ الرهان")
    @app_commands.guild_only()
    async def slots(self, interaction: discord.Interaction, bet: app_commands.Range[int, 10, 100000]) -> None:
        assert interaction.guild is not None
        if not await self._spend_bet(interaction, bet):
            return

        def reels_text(reels: list[str], spinning: bool = False) -> str:
            shown = ["🔄" if spinning else r for r in reels]
            return "🎰 | " + " | ".join(shown) + " |"

        reels = random.choices(SLOT_EMOJIS, weights=SLOT_WEIGHTS, k=3)
        embed = discord.Embed(title="🎰 السلوتس", description=reels_text(reels, True), color=Colors.GOLD)
        await interaction.response.send_message(embed=embed)
        await asyncio.sleep(1.5)

        if len(set(reels)) == 1:
            payout = bet * SLOT_PAYOUT[reels[0]]
            title, color = "🎊 **جاكبوت!**", Colors.GOLD
        elif len(set(reels)) == 2:
            payout = bet
            title, color = "✨ اتنين زي بعض!", Colors.SUCCESS
        else:
            payout = 0
            title, color = "😢 حظ أوفر المرة الجاية", Colors.ERROR
        bal = await self.bot.db.add_balance(interaction.guild.id, interaction.user.id, payout)  # type: ignore[attr-defined]
        net = payout - bet
        sign = f"+{fmt_num(net)}" if net > 0 else ("±0" if net == 0 else f"-{fmt_num(-net)}")
        embed = discord.Embed(
            title="🎰 السلوتس",
            description=f"{reels_text(reels)}\n\n{title}\nالنتيجة: **{sign}** {COIN}\nرصيدك: **{fmt_num(bal)}** {COIN}",
            color=color,
        )
        await interaction.edit_original_response(embed=embed)

    # ------------------------------------------------------------ بلاك جاك
    @app_commands.command(name="blackjack", description="بلاك جاك ضد الديلر")
    @app_commands.describe(bet="مبلغ الرهان")
    @app_commands.guild_only()
    async def blackjack(self, interaction: discord.Interaction, bet: app_commands.Range[int, 10, 100000]) -> None:
        assert interaction.guild is not None
        if not await self._spend_bet(interaction, bet):
            return
        view = BlackjackView(self.bot, interaction.user, interaction.guild.id, bet, interaction)
        await interaction.response.send_message(embed=view.make_embed(), view=view)
        if hand_value(view.player) == 21:
            await view.finish("blackjack")

    # ------------------------------------------------------------ عملة
    @app_commands.command(name="coinflip", description="اقلب عملة — راهن لو عايز")
    @app_commands.describe(side="اختار وش ولا كتابة", bet="مبلغ الرهان (اختياري)")
    @app_commands.choices(side=[
        app_commands.Choice(name="وش 🪙", value="heads"),
        app_commands.Choice(name="كتابة 📜", value="tails"),
    ])
    @app_commands.guild_only()
    async def coinflip(
        self,
        interaction: discord.Interaction,
        side: app_commands.Choice[str],
        bet: app_commands.Range[int, 0, 100000] = 0,
    ) -> None:
        assert interaction.guild is not None
        if bet > 0 and not await self._spend_bet(interaction, bet):
            return
        result = random.choice(["heads", "tails"])
        names = {"heads": "وش 🪙", "tails": "كتابة 📜"}
        won = result == side.value
        text = f"العملة وقعت على **{names[result]}**\n"
        db = self.bot.db  # type: ignore[attr-defined]
        if won:
            text += "🎉 كسبت!"
            if bet:
                bal = await db.add_balance(interaction.guild.id, interaction.user.id, bet * 2)
                text += f" +{fmt_num(bet)} {COIN} (رصيدك {fmt_num(bal)})"
        else:
            text += "😢 خسرت!"
            if bet:
                bal = await db.get_balance(interaction.guild.id, interaction.user.id)
                text += f" -{fmt_num(bet)} {COIN} (رصيدك {fmt_num(bal)})"
        embed = discord.Embed(title="🪙 قلب العملة", description=text, color=Colors.SUCCESS if won else Colors.ERROR)
        await interaction.response.send_message(embed=embed)

    # ------------------------------------------------------------ زهرة
    @app_commands.command(name="dice", description="ارمي زهرة")
    @app_commands.describe(sides="عدد الأوجه (الافتراضي 6)")
    async def dice(self, interaction: discord.Interaction, sides: app_commands.Range[int, 2, 1000] = 6) -> None:
        await interaction.response.send_message(f"🎲 رميت زهرة {sides} أوجه وطلعلك **{random.randint(1, sides)}**")

    # ------------------------------------------------------------ 8ball
    @app_commands.command(name="8ball", description="اسأل الكرة السحرية")
    @app_commands.describe(question="سؤالك")
    async def eight_ball(self, interaction: discord.Interaction, question: app_commands.Range[str, 3, 200]) -> None:
        embed = discord.Embed(color=Colors.DARK)
        embed.add_field(name="❓ السؤال", value=question, inline=False)
        embed.add_field(name="🎱 الإجابة", value=random.choice(EIGHT_BALL), inline=False)
        await interaction.response.send_message(embed=embed)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Games(bot))