"""Run the private Telegram channel subscription bot."""
from __future__ import annotations

import asyncio
import logging
import os
from contextlib import suppress

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from dotenv import load_dotenv

from bot.access import Access
from bot.admin import build_admin_router
from bot.admin_ops import sync_localized_commands
from bot.automation import Automation
from bot.owners import parse_owner_ids
from bot.payments import build_payment_router
from bot.store import Store
from bot.user import build_user_router


async def _sweeper(access: Access, automation: Automation) -> None:
    while True:
        try:
            await access.sweep()
        except asyncio.CancelledError:
            raise
        except Exception:
            logging.getLogger(__name__).exception("Ошибка фоновой проверки подписок")
        try:
            await automation.tick()
        except asyncio.CancelledError:
            raise
        except Exception:
            logging.getLogger(__name__).exception("Ошибка фоновой автоматизации")
        await asyncio.sleep(300)


async def run() -> None:
    load_dotenv()
    token = os.getenv("BOT_TOKEN", "").strip()
    if not token:
        raise RuntimeError("В .env нужно указать BOT_TOKEN")
    owner_ids = parse_owner_ids(os.getenv("OWNER_IDS"), os.getenv("OWNER_ID"))
    if not owner_ids:
        raise RuntimeError(
            "В .env нужно указать OWNER_IDS (или OWNER_ID) — один или несколько Telegram ID через запятую"
        )
    database_path = os.getenv("DATABASE_PATH", "data/bot.sqlite3").strip() or "data/bot.sqlite3"
    logging.getLogger(__name__).info("Starting bot with %d owner(s)", len(owner_ids))

    store = Store(database_path)
    bot = Bot(token=token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    access = Access(bot, store, owner_ids)
    automation = Automation(bot, store, owner_ids)
    dispatcher = Dispatcher()
    dispatcher.include_router(access.router)
    dispatcher.include_router(build_payment_router(store, access, owner_ids))
    dispatcher.include_router(build_admin_router(owner_ids, store, access, automation))
    dispatcher.include_router(build_user_router(store, access, owner_ids))

    await sync_localized_commands(bot, store.default_lang())
    sweeper = asyncio.create_task(_sweeper(access, automation))
    try:
        await bot.delete_webhook(drop_pending_updates=False)
        await dispatcher.start_polling(bot, allowed_updates=dispatcher.resolve_used_update_types())
    finally:
        sweeper.cancel()
        with suppress(asyncio.CancelledError):
            await sweeper
        await bot.session.close()
        store.close()


if __name__ == "__main__":
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO").upper())
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        pass
