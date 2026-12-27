import asyncio
import os
import time

from aiogram import Bot, Dispatcher, F
from aiogram.types import Message, BusinessConnection
from aiohttp import web

bot = Bot(token=os.getenv("BOT_TOKEN"))
dp = Dispatcher()

owners = {}
last_reply = {}


@dp.message(F.text == "/start")
async def start(m: Message):
    await m.answer(
        "Salom! Men kotib botman.\n\n"
        "Meni profilingga ulash uchun:\n"
        "Sozlamalar -> Akkaunt -> Chat automation -> shu botni tanla"
    )


@dp.business_connection()
async def on_connection(conn: BusinessConnection):
    owners[conn.id] = conn.user.id
    print("Ulandi:", conn.user.id, "yoqilgan:", conn.is_enabled)


@dp.business_message(F.text)
async def on_business_message(m: Message):
    if m.sender_business_bot:
        return
    if owners.get(m.business_connection_id) == m.from_user.id:
        return

    now = time.time()
    if now - last_reply.get(m.chat.id, 0) < 30:
        return
    last_reply[m.chat.id] = now

    text = m.text.lower()
    if "narx" in text or "qancha" in text:
        javob = "Assalomu alaykum! Narxlar bo'yicha hozir batafsil yozib yuboraman"
    elif "salom" in text:
        javob = "Va alaykum assalom! Qanday yordam bera olaman?"
    else:
        javob = "Xabaringizni oldim, tez orada javob beraman"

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
