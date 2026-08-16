"""Reja Bot — kirish nuqtasi."""
import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.types import BotCommand

from app import config, db, handlers, scheduler

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-7s %(name)s: %(message)s",
)
log = logging.getLogger("reja-bot")


async def set_commands(bot: Bot) -> None:
    await bot.set_my_commands([
        BotCommand(command="bugun", description="Bugungi kun tartibi"),
        BotCommand(command="ertaga", description="Ertangi kun tartibi"),
        BotCommand(command="hafta", description="Yaqin 7 kun"),
        BotCommand(command="bosh", description="Bugungi bo'sh vaqtlar"),
        BotCommand(command="joylar", description="Joylar va yo'l vaqti"),
        BotCommand(command="takroriy", description="Takrorlanuvchi ishlar"),
        BotCommand(command="vaqt", description="Vaqt mintaqasi va ertalabki xulosa"),
        BotCommand(command="yordam", description="Yordam"),
    ])


async def main() -> None:
    config.validate()
    db.connect()
    log.info("Baza: %s", config.DB_PATH)

    bot = Bot(
        token=config.BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher()
    dp.include_router(handlers.router)

    await set_commands(bot)
    me = await bot.get_me()
    log.info("Bot ishga tushdi: @%s", me.username)

    task = asyncio.create_task(scheduler.run(bot))
    try:
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        task.cancel()
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        log.info("To'xtatildi")
