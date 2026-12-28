import asyncio, os, time, re
from datetime import datetime, timezone, timedelta
from aiogram import Bot, Dispatcher, F
from aiogram.types import Message, BusinessConnection, BufferedInputFile, InlineKeyboardMarkup, InlineKeyboardButton, CallbackQuery
from aiohttp import web
import edge_tts, imageio_ffmpeg

bot = Bot(token=os.getenv("BOT_TOKEN"))
dp = Dispatcher()
db = None
waiting = {}
last_reply = {}
VOICES = {"madina": ("Madina (ayol)", "uz-UZ-MadinaNeural"), "sardor": ("Sardor (erkak)", "uz-UZ-SardorNeural")}
DEFAULT_TEXT = "Assalomu alaykum! Xabaringizni oldim, tez orada javob beraman"
SAMPLE = "Assalomu alaykum! Men hozir bandman, xabaringizni oldim, tez orada javob beraman"

async def db_init():
    global db
    import asyncpg
    db = await asyncpg.connect(os.getenv("DATABASE_URL"))
    await db.execute("CREATE TABLE IF NOT EXISTS users(user_id BIGINT PRIMARY KEY, voice TEXT DEFAULT 'madina', reply_text TEXT, start_hour INT DEFAULT 0, end_hour INT DEFAULT 24, enabled BOOLEAN DEFAULT TRUE)")
    await db.execute("CREATE TABLE IF NOT EXISTS connections(conn_id TEXT PRIMARY KEY, user_id BIGINT)")
    await db.execute("CREATE TABLE IF NOT EXISTS disabled(owner_id BIGINT, chat_id BIGINT, PRIMARY KEY(owner_id, chat_id))")
    print("Baza tayyor")

async def get_user(uid):
    row = await db.fetchrow("SELECT * FROM users WHERE user_id=$1", uid)
    if not row:
        await db.execute("INSERT INTO users(user_id, reply_text) VALUES($1,$2)", uid, DEFAULT_TEXT)
        row = await db.fetchrow("SELECT * FROM users WHERE user_id=$1", uid)
    return row

async def make_voice(text, key):
    comm = edge_tts.Communicate(text, VOICES[key][1])
    mp3 = b""
    async for chunk in comm.stream():
        if chunk["type"] == "audio":
            mp3 += chunk["data"]
    proc = await asyncio.create_subprocess_exec(imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-i", "pipe:0", "-c:a", "libopus", "-b:a", "32k", "-f", "ogg", "pipe:1", stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
    ogg, _ = await proc.communicate(mp3)
    return ogg

def status(u):
    vaqt = "24 soat" if (u["start_hour"], u["end_hour"]) == (0, 24) else f"{u['start_hour']}:00 - {u['end_hour']}:00"
    return f"🎙 Ovoz: {VOICES[u['voice']][0]}\n✍️ Matn: {u['reply_text']}\n🕐 Vaqt: {vaqt}\n{'✅ Yoqilgan' if u['enabled'] else '⛔ Ochirilgan'}"

def menu(u):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🎙 Ovozni ozgartirish", callback_data="voice")],
        [InlineKeyboardButton(text="✍️ Matnni ozgartirish", callback_data="text")],
        [InlineKeyboardButton(text="🕐 Vaqtni ozgartirish", callback_data="time")],
        [InlineKeyboardButton(text="⏸ Ochirish" if u["enabled"] else "▶️ Yoqish", callback_data="toggle")],
    ])

def time_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🌙 22:00 - 6:00", callback_data="settime:22:6")],
        [InlineKeyboardButton(text="☀️ 7:00 - 19:00", callback_data="settime:7:19")],
        [InlineKeyboardButton(text="🕐 24 soat", callback_data="settime:0:24")],
        [InlineKeyboardButton(text="✍️ Ozim yozaman", callback_data="customtime")],
    ])

async def ask_voice(chat_id):
    await bot.send_message(chat_id, "🎙 Avval ovozni tanlaymiz. Ozbek tilida gapiradigan ovozlar mana bular, namunalarini eshit:")
    for key, (name, _) in VOICES.items():
        ogg = await make_voice(SAMPLE, key)
        kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=f"✅ {name} ni tanlash", callback_data=f"setvoice:{key}")]])
        await bot.send_voice(chat_id, BufferedInputFile(ogg, filename="namuna.ogg"), caption=name, reply_markup=kb)

@dp.message(F.text == "/start")
async def start(m: Message):
    await get_user(m.from_user.id)
    await m.answer("Salom! Men kotib botman 🤖\nSen yoqligingda chatlaringga ovozli javob beraman. Sen o'zing yozgan chatda esa tohtab turaman.")
    await ask_voice(m.chat.id)

@dp.message(F.text == "/sozlama")
async def settings(m: Message):
    u = await get_user(m.from_user.id)
    await m.answer(status(u), reply_markup=menu(u))

@dp.message(F.text == "/reset")
async def reset(m: Message):
    await db.execute("DELETE FROM disabled WHERE owner_id=$1", m.from_user.id)
    await m.answer("Boldi, bot hamma chatingda qayta yoqildi.")

@dp.callback_query(F.data == "voice")
async def voice_cb(c: CallbackQuery):
    await ask_voice(c.message.chat.id)
    await c.answer()

@dp.callback_query(F.data.startswith("setvoice:"))
async def setvoice_cb(c: CallbackQuery):
    key = c.data.split(":")[1]
    await get_user(c.from_user.id)
    await db.execute("UPDATE users SET voice=$1 WHERE user_id=$2", key, c.from_user.id)
    waiting[c.from_user.id] = "text"
    await c.message.answer(f"✅ {VOICES[key][0]} tanlandi.\n\n✍️ Endi ayting: siz yoqligingizda chatlaringizga nima deymiz?\nMatnni yozib yuboring:")
    await c.answer()

@dp.callback_query(F.data == "text")
async def text_cb(c: CallbackQuery):
    waiting[c.from_user.id] = "text"
    await c.message.answer("✍️ Siz yoqligingizda chatlaringizga nima deymiz? Matnni yozib yuboring:")
    await c.answer()

@dp.callback_query(F.data == "time")
async def time_cb(c: CallbackQuery):
    await c.message.answer("🕐 Har kuni qaysi vaqtda javob beray?", reply_markup=time_kb())
    await c.answer()

@dp.callback_query(F.data == "customtime")
async def customtime_cb(c: CallbackQuery):
    waiting[c.from_user.id] = "time"
    await c.message.answer("Vaqtni yozing, masalan: 22-6 yoki 7-19")
    await c.answer()

@dp.callback_query(F.data.startswith("settime:"))
async def settime_cb(c: CallbackQuery):
    _, s, e = c.data.split(":")
    await get_user(c.from_user.id)
    await db.execute("UPDATE users SET start_hour=$1, end_hour=$2 WHERE user_id=$3", int(s), int(e), c.from_user.id)
    u = await get_user(c.from_user.id)
    await c.message.answer("✅ Tayyor!\n\n" + status(u) + "\n\nEndi ulash qoldi:\nSozlamalar -> Akkaunt -> Chat automation -> shu botni tanlang\n\nOzgartirish uchun /sozlama", reply_markup=menu(u))
    await c.answer()

@dp.callback_query(F.data == "toggle")
async def toggle_cb(c: CallbackQuery):
    u = await get_user(c.from_user.id)
    await db.execute("UPDATE users SET enabled=$1 WHERE user_id=$2", not u["enabled"], c.from_user.id)
    u = await get_user(c.from_user.id)
    await c.message.answer(status(u), reply_markup=menu(u))
    await c.answer()

@dp.message(F.text & ~F.text.startswith("/"))
async def waiting_msg(m: Message):
    action = waiting.pop(m.from_user.id, None)
    if action == "text":
        await get_user(m.from_user.id)
        await db.execute("UPDATE users SET reply_text=$1 WHERE user_id=$2", m.text[:500], m.from_user.id)
        u = await get_user(m.from_user.id)
        ogg = await make_voice(u["reply_text"], u["voice"])
        await m.answer_voice(BufferedInputFile(ogg, filename="namuna.ogg"), caption="✅ Mana shunaqa eshitiladi")
        await m.answer("🕐 Endi vaqtni belgilaymiz. Har kuni qaysi vaqtda javob beray?", reply_markup=time_kb())
    elif action == "time":
        nums = re.findall(r"\d+", m.text)
        if len(nums) < 2:
            waiting[m.from_user.id] = "time"
            await m.answer("Tushunmadim, masalan 22-6 deb yozing")
            return
        s, e = int(nums[0]) % 24, int(nums[1]) % 24
        if e == 0:
            e = 24
        await get_user(m.from_user.id)
        await db.execute("UPDATE users SET start_hour=$1, end_hour=$2 WHERE user_id=$3", s, e, m.from_user.id)
        u = await get_user(m.from_user.id)
        await m.answer("✅ Tayyor!\n\n" + status(u) + "\n\nEndi ulash qoldi:\nSozlamalar -> Akkaunt -> Chat automation -> shu botni tanlang", reply_markup=menu(u))

def in_time(u):
    hour = datetime.now(timezone(timedelta(hours=5))).hour
    s, e = u["start_hour"], u["end_hour"]
    if s == e or (s, e) == (0, 24):
        return True
    return s <= hour < e if s < e else hour >= s or hour < e

@dp.business_connection()
async def on_connection(conn: BusinessConnection):
    await get_user(conn.user.id)
    await db.execute("INSERT INTO connections VALUES($1,$2) ON CONFLICT (conn_id) DO UPDATE SET user_id=$2", conn.id, conn.user.id)
    print("Ulandi:", conn.user.id)

@dp.business_message(F.text)
async def on_business_message(m: Message):
    if m.sender_business_bot:
        return
    owner_id = await db.fetchval("SELECT user_id FROM connections WHERE conn_id=$1", m.business_connection_id)
    if owner_id is None:
        return
    if m.from_user.id != m.chat.id:
        if m.text.strip().lower() == ".on":
            await db.execute("DELETE FROM disabled WHERE owner_id=$1 AND chat_id=$2", owner_id, m.chat.id)
        else:
            await db.execute("INSERT INTO disabled VALUES($1,$2) ON CONFLICT DO NOTHING", owner_id, m.chat.id)
        return
    u = await get_user(owner_id)
    if not u["enabled"] or not in_time(u):
        return
    if await db.fetchval("SELECT 1 FROM disabled WHERE owner_id=$1 AND chat_id=$2", owner_id, m.chat.id):
        return
    key = (owner_id, m.chat.id)
    now = time.time()
    if now - last_reply.get(key, 0) < 30:
        return
    last_reply[key] = now
    try:
        await bot.send_chat_action(chat_id=m.chat.id, action="record_voice", business_connection_id=m.business_connection_id)
        ogg = await make_voice(u["reply_text"], u["voice"])
        await bot.send_voice(chat_id=m.chat.id, voice=BufferedInputFile(ogg, filename="javob.ogg"), business_connection_id=m.business_connection_id)
    except Exception as e:
        print("Ovoz xatosi:", e)
        await bot.send_message(chat_id=m.chat.id, text=u["reply_text"], business_connection_id=m.business_connection_id)

async def health(request):
    return web.Response(text="Bot ishlayapti")

async def main():
    await db_init()
    app = web.Application()
    app.router.add_get("/", health)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", int(os.getenv("PORT", 10000))).start()
    await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())

if __name__ == "__main__":
    asyncio.run(main())
