import asyncio
import os
import time

from aiogram import Bot, Dispatcher, F
from aiogram.types import Message, BusinessConnection, BufferedInputFile
from aiohttp import web
import edge_tts
import imageio_ffmpeg

bot = Bot(token=os.getenv("BOT_TOKEN"))
dp = Dispatcher()

owners = {}
last_reply = {}
disabled_chats = set()

@dp.message(F.text == "/start")
async def start(m: Message):
    await m.answer(
        "Salom! Men kotib botman.\n\n"
        "Meni profilingga ulash uchun:\n"
        "Sozlamalar -> Akkaunt -> Chat automation -> shu botni tanla"
    )

@dp.message(F.text == "/reset")
async def reset(m: Message):
    disabled_chats.clear()
    last_reply.clear()
    await m.answer("Boldi, bot hamma chatda qayta yoqildi.")

async def make_voice(text: str) -> bytes:
    communicate = edge_tts.Communicate(text, "uz-UZ-MadinaNeural")
    mp3 = b""
    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            mp3 += chunk["data"]
    proc = await asyncio.create_subprocess_exec(
        imageio_ffmpeg.get_ffmpeg_exe(),
        "-y", "-i", "pipe:0",
        "-c:a", "libopus", "-b:a", "32k",
        "-f", "ogg", "pipe:1",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    ogg, _ = await proc.communicate(mp3)
    return ogg

@dp.business_connection()
async def on_connection(conn: BusinessConnection):
    owners[conn.id] = conn.user.id
    print("Ulandi:", conn.user.id, "yoqilgan:", conn.is_enabled)

@dp.business_message(F.text)
async def on_business_message(m: Message):
    if m.sender_business_bot:
        return

    if m.from_user.id != m.chat.id:
        if m.text.strip().lower() == ".on":
            disabled_chats.discard(m.chat.id)
        else:
            disabled_chats.add(m.chat.id)
        return

    if m.chat.id in disabled_chats:
        return

    now = time.time()
    if now - last_reply.get(m.chat.id, 0) < 30:
        return
    last_reply[m.chat.id] = now

    text = m.text.lower()
    if "narx" in text or "qancha" in text:
        javob = "Assalomu alaykum! Narxlar boyicha hozir batafsil yozib yuboraman"
    elif "salom" in text:
        javob = "Va alaykum assalom! Qanday yordam bera olaman?"
    else:
        javob = "Xabaringizni oldim, tez orada javob beraman"

    try:
        await bot.send_chat_action(
            chat_id=m.chat.id,
            action="record_voice",
            business_connection_id=m.business_connection_id,
        )
        ogg = await make_voice(javob)
        await bot.send_voice(
            chat_id=m.chat.id,
            voice=BufferedInputFile(ogg, filename="javob.ogg"),
            business_connection_id=m.business_connection_id,
        )
    except Exception as e:
        print("Ovoz xatosi:", e)
        await bot.send_message(
            chat_id=m.chat.id,
            text=javob,
            business_connection_id=m.business_connection_id,
        )

async def health(request):
    return web.Response(text="Bot ishlayapti")

async def main():
    app = web.Application()
    app.router.add_get("/", health)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", int(os.getenv("PORT", 10000)))
    await site.start()
    await dp.start_polling(
        bot,
        allowed_updates=dp.resolve_used_update_types(),
    )

if __name__ == "__main__":
    asyncio.run(main())
