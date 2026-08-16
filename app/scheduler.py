"""Fon jarayoni: eslatmalar, ertalabki xulosa, takroriy ishlarni yaratish.

Har TICK_SECONDS soniyada bazani tekshiradi. Bu APScheduler'dan
ishonchliroq — bot qayta ishga tushsa ham hech narsa yo'qolmaydi.
"""
import asyncio
import logging

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError

from . import config, db, keyboards as kb, planner as P, timeutil as T

log = logging.getLogger(__name__)


def _col(row, name, default=""):
    try:
        v = row[name]
    except (IndexError, KeyError):
        return default
    return default if v is None else v


async def _send_reminders(bot: Bot) -> None:
    now = T.now_ts()
    db.drop_stale_reminders(now)
    for r in db.due_reminders(now):
        user = db.ensure_user(r["tg_id"])
        tzname = user["tz"]
        left = max(0, int(round((r["start_ts"] - now) / 60.0)))
        kind = r["kind"] if "kind" in r.keys() else "before"
        if kind == "departure":
            head = f"🚶 <b>Chiqish vaqti!</b> Yo'l {T.fmt_duration(r['offset_min'])}"
        elif r["offset_min"] >= 60:
            head = "🔔 <b>1 soatdan keyin</b>"
        else:
            head = "⏰ <b>10 daqiqadan keyin</b>"
        loc = f"\n📍 {r['location']}" if r["location"] else ""
        text = (f"{head}\n\n<b>{r['title']}</b>{loc}\n"
                f"🕒 {T.fmt_range(r['start_ts'], r['duration_min'], tzname)}"
                f" ({T.fmt_duration(r['duration_min'])})")
        if left and abs(left - r["offset_min"]) > 2:
            text += f"\n<i>Boshlanishiga {T.fmt_duration(left)} qoldi.</i>"
        try:
            await bot.send_message(r["tg_id"], text, reply_markup=kb.reminder_kb(r["event_id"]))
            db.mark_reminder_sent(r["id"])
        except TelegramAPIError:
            log.exception("Eslatma yuborilmadi: %s", r["id"])
            db.mark_reminder_sent(r["id"])


async def _morning_and_recurring(bot: Bot) -> None:
    for user in db.all_users():
        tg_id = user["tg_id"]
        tzname = user["tz"]
        local = T.local_now(tzname)
        today = local.strftime("%Y-%m-%d")

        # Takroriy ishlarni kuniga bir marta yaratamiz
        if user["last_materialized"] != today:
            try:
                P.materialize_recurrences(tg_id, tzname)
                db.set_user_field(tg_id, "last_materialized", today)
            except Exception:
                log.exception("Takroriy ishlarni yaratishda xato: %s", tg_id)

        # Ertalabki xulosa
        if user["last_morning"] != today:
            target = local.replace(hour=user["morning_hour"], minute=user["morning_minute"],
                                   second=0, microsecond=0)
            if local >= target:
                # Bot uzoq o'chib turgan bo'lsa, kechqurun eski xulosani yubormaymiz
                if (local - target).total_seconds() <= 6 * 3600:
                    try:
                        await bot.send_message(tg_id, P.morning_text(tg_id, tzname))
                    except TelegramAPIError:
                        log.exception("Ertalabki xulosa yuborilmadi: %s", tg_id)
                db.set_user_field(tg_id, "last_morning", today)

        # Kechqurungi tekshiruv
        if config.EVENING_ENABLED and _col(user, "last_evening") != today:
            target = local.replace(hour=config.EVENING_HOUR, minute=config.EVENING_MINUTE,
                                   second=0, microsecond=0)
            if local >= target:
                if (local - target).total_seconds() <= 3 * 3600:
                    result = P.evening_check(tg_id, tzname)
                    if result:
                        text, evs = result
                        try:
                            await bot.send_message(tg_id, text,
                                                   reply_markup=kb.evening_kb(evs))
                        except TelegramAPIError:
                            log.exception("Kechqurungi xabar yuborilmadi: %s", tg_id)
                db.set_user_field(tg_id, "last_evening", today)


async def run(bot: Bot) -> None:
    log.info("Scheduler ishga tushdi (har %s soniyada)", config.TICK_SECONDS)
    while True:
        try:
            await _send_reminders(bot)
            await _morning_and_recurring(bot)
        except Exception:
            log.exception("Scheduler siklida xato")
        await asyncio.sleep(config.TICK_SECONDS)
