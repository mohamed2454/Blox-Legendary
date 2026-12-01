# 🤖 X Bot — بوت ديسكورد متكامل (Python)

بوت شغال **بالبريفكس `--` وبالـ Slash Commands** (نفس الأمر بالطريقتين: `--rank` أو `/rank`)، مع الأزرار والقوائم والنماذج (Modals)، وبيحفظ كل حاجة في قاعدة بيانات SQLite.

## ✨ المميزات

| القسم | الإمكانيات |
|---|---|
| 👋 **الترحيب** | رسالة الترحيب = **صورة الترحيب بتاعة السيرفر** (`assets/welcome.jpg`) + نص مخصص + رتبة تلقائية + رسائل مغادرة + ترحيب في الخاص |
| 🎫 **التذاكر** (على طريقة Ticket Tool / Wick) | لوحة بـ**أزرار أو قائمة** • نافذة (موضوع + تفاصيل) • حد أقصى للتذاكر لكل عضو • استلام/تحرير • إغلاق بسبب • بعد الإغلاق: أزرار **فتح من جديد / سجل / حذف** • سجل HTML للوج وللعضو • إغلاق تلقائي لعدم النشاط • أوامر `--close` `--add` `--remove` `--rename` |
| 🎭 **الرتب** | `--addrole` `--removerole` `--roleall` `--unroleall` `--createrole` `--deleterole` `--roleinfo` (مع فحص هرمية الرتب) |
| 🔒 **الرومات** | `--lock` `--unlock` `--hide` `--unhide` `--lockall` `--unlockall` `--slowmode` `--purge` |
| ➖ **أمر الخط** | اكتب `خط` في أي روم ← البوت يمسح رسالتك ويبعت **صورة الخط** (`assets/line.png`). متاح للإدارة افتراضياً، و`--linemode everyone` يفتحه للكل |
| 📝 **التقديم** | نموذج بـ 5 أسئلة • مراجعة بأزرار قبول/رفض • رتبة تلقائية عند القبول • سبب الرفض • إشعار في الخاص |
| 🎉 **الجيف أواي** | زر اشتراك/انسحاب • مدة (`1h30m`) • عدة فائزين • رتبة مطلوبة • إنهاء تلقائي حتى بعد إعادة تشغيل البوت • Reroll |
| 🎮 **الألعاب** | حجر ورقة مقص • إكس أو (لاعبين) • مسابقة معلومات • تخمين الرقم • سلوتس • بلاك جاك • عملة • زهرة • 8ball |
| 💰 **الاقتصاد** | `--balance` `--daily` `--work` `--give` `--richest` (مرتبط بألعاب الرهان) |
| 📈 **المستويات** | XP من الرسائل • `--rank` كارت بصورة • `--top` ليدربورد • رتب تلقائية عند مستويات معينة |
| 🛡️ **الإدارة** | `--kick` `--ban` `--unban` `--timeout` `--warn` ... • سجلات • أوتو مود (منع دعوات + منع سبام) |
| 🧰 **أدوات** | `--help` بقائمة أقسام • serverinfo • userinfo • avatar • botinfo • poll • suggest • `/config` |

معظم الإعدادات بتتعمل من جوه ديسكورد من غير ما تعدل كود. كل أمر ليه أسماء عربي كمان، مثلاً `--رانك` `--قفل` `--فتح` `--رصيد`.

## 🚀 التشغيل

**المتطلبات:** Python **3.10 أو أحدث**.

```bash
pip install -r requirements.txt
cp .env.example .env     # وبعدين افتح .env وحط التوكن
python main.py
```

### 1) إنشاء البوت
1. ادخل على [Discord Developer Portal](https://discord.com/developers/applications) ← **New Application**.
2. من تبويب **Bot** خد الـ **Token** وحطه في `.env`.
3. فعّل الـ **Privileged Gateway Intents** دول (ضروري):
   - ✅ **Server Members Intent**
   - ✅ **Message Content Intent**

### 2) دعوة البوت
من **OAuth2 → URL Generator** اختار الـ scopes: `bot` و `applications.commands`، وفي الصلاحيات الأسهل **Administrator**، أو على الأقل:
`Manage Roles, Manage Channels, Kick Members, Ban Members, Moderate Members, Manage Messages, Send Messages, Embed Links, Attach Files, Read Message History, Add Reactions, View Channels`.

> ⚠️ لازم تحط رتبة البوت **فوق** الرتب اللي هيديها (رتبة الترحيب، رتبة القبول، رتب المستويات).

### 3) ظهور الأوامر
- **تلقائي:** الأوامر بتتسجل عامة وممكن تاخد شوية وقت تظهر.
- **فوري للتجربة:** حط ID سيرفرك في `DEV_GUILD_ID` جوه `.env`.

## ⌨️ أوامر البريفكس `--`

البريفكس `--` ثابت (بيتغير من `PREFIX` في `utils/helpers.py`)، وكمان بيشتغل بمنشن البوت. أمثلة:

```
--rank                      --rank @عضو
--lock                      --lock #general        --unlock
--addrole @عضو VIP          --removerole @عضو VIP
--kick @عضو السبب           --timeout @عضو 10m السبب
--purge 20                  --slowmode 5
--close تم الحل             --claim                --add @عضو
```

## 🖼️ هوية السيرفر (فولدر `assets/`)

| الملف | بيتستخدم في |
|---|---|
| `welcome.jpg` | رسالة الترحيب |
| `logo.png` | شعار في التذاكر والمساعدة والخاص |
| `banner.png` | لوحة التذاكر و`--help` |
| `line.png` | أمر الخط (`خط`) |

استبدل أي صورة بنفس الاسم وهتتغير مباشرة (من غير تعديل كود).

## ⚙️ إعداد السيرفر (من جوه ديسكورد)

```
/welcome setup channel:#welcome role:@Member
/ticket-setup channel:#support category:Tickets support_role:@Support log_channel:#ticket-logs style:buttons
/ticket-config max_tickets:2 autoclose_hours:48
/apply-setup channel:#apply review_channel:#staff-apps accept_role:@Staff
/levels setrole level:5 role:@Active
/modlog channel:#mod-logs
/automod invites enabled:True
/suggest-channel channel:#suggestions
/config          ← يعرضلك حالة كل الإعدادات
```

## 🗂️ هيكل المشروع

```
x-bot/
├── main.py            # نقطة التشغيل + معالج الأخطاء
├── database.py        # قاعدة البيانات (SQLite)
├── cogs/              # كل قسم في ملف مستقل
│   ├── welcome.py  tickets.py  roles.py  line.py  applications.py  giveaways.py
│   ├── games.py    economy.py  levels.py        moderation.py  utility.py
├── utils/
│   ├── helpers.py     # ألوان، تنسيق وقت، قراءة المدد
│   └── imaging.py     # رسم صورة الترحيب وكارت الرانك
├── assets/            # حط هنا font.ttf لو عايز خط مخصوص للصور
└── data/              # قاعدة البيانات بتتعمل هنا تلقائياً
```

## 🎨 تخصيص

- **أنواع التذاكر:** عدّل قائمة `TICKET_TYPES` أعلى `cogs/tickets.py` (حد أقصى 5 لو بتستخدم الأزرار).
- **أسئلة التقديم:** عدّل `QUESTIONS` في `cogs/applications.py` (الحد الأقصى 5 أسئلة بحكم ديسكورد).
- **أسئلة المسابقة:** زوّد على قائمة `TRIVIA` في `cogs/games.py`.
- **سرعة الـ XP والمكافآت:** الثوابت أعلى `levels.py` و `economy.py`.
- **خط الصور:** حط ملف `font.ttf` في فولدر `assets` (يفضل خط بيدعم العربي زي Cairo أو Tajawal).
- **إضافة قسم جديد:** اعمل ملف في `cogs/` فيه `async def setup(bot)` وضيفه لقائمة `COGS` في `main.py`.

## 🩺 مشاكل شائعة

| المشكلة | الحل |
|---|---|
| الأوامر مش بتظهر | استنى شوية أو استخدم `DEV_GUILD_ID`، وتأكد إنك دعيت البوت بـ scope `applications.commands` |
| `PrivilegedIntentsRequired` | فعّل Members و Message Content من Developer Portal |
| الترحيب مش بيدي الرتبة | ارفع رتبة البوت فوق الرتبة المطلوبة |
| المستويات مش شغالة | تأكد إن **Message Content Intent** متفعل |
