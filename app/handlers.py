"""Telegram handlerlari: xabarlar, komandalar va tugmalar."""
import logging
import re

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from . import ai, config, db, keyboards as kb, planner as P, timeutil as T

log = logging.getLogger(__name__)
router = Router()

HELP = """👋 <b>Men sizning kunlik reja yordamchingizman.</b>

Menga oddiy tilda yozing — men vaqtni o'zim tushunaman:

• «soat 13:00 da do'stim bilan kinoga, 2 soat»
• «ertaga 10 da shifokorga, yarim soat»
• «14:00 da ustozim bilan uchrashuv»
• «kinoga borolmayman, bekor qil»
• «kinodan 15:30 da chiqdim»
• «hammasini 30 daqiqa keyinroqqa sur»
• «har dushanba va payshanba 07:00 da sport, 1 soat»
• «kinoteatrga borish 30 daqiqa» — yo'l vaqtini eslab qoladi
• «ertaga qachon bo'shman?» — bo'sh oraliqlarni ko'rsatadi

🔔 <b>Eslatmalar:</b> har bir ishdan <b>1 soat</b> va <b>10 daqiqa</b> oldin.
🚶 Yo'l vaqti ma'lum bo'lsa — <b>uydan chiqish vaqtida</b> ham eslataman.
☀️ <b>Ertalabki xulosa:</b> har kuni soat {morning} da butun kun tartibi.
🌙 <b>Kechqurun {evening} da:</b> belgilanmagan ishlarni so'rayman.
⚠️ Yangi ish band vaqtga tushsa yoki yo'lga ulgurmasangiz — ogohlantiraman.

<b>Komandalar</b>
/bugun — bugungi kun tartibi
/ertaga — ertangi kun
/hafta — yaqin 7 kun
/bosh — bugungi bo'sh vaqtlar
/joylar — joylar va yo'l vaqti
/takroriy — takrorlanuvchi ishlar
/vaqt — vaqt mintaqasi va ertalabki xulosa soati
/yordam — shu yordam"""


def _help_text(user) -> str:
    return HELP.format(
        morning=f"{user['morning_hour']:02d}:{user['morning_minute']:02d}",
        evening=f"{config.EVENING_HOUR:02d}:{config.EVENING_MINUTE:02d}",
    )

DURATION_RE = re.compile(
    r"^\s*(?:(\d+(?:[.,]\d+)?)\s*(soat|s|h|hour)\w*)?\s*"
    r"(?:(\d+)\s*(daqiqa|daq|min|m)\w*)?\s*$", re.I)


def _parse_duration(text: str) -> int | None:
    """«2 soat», «30 daqiqa», «1 soat 30 daqiqa», «90» -> daqiqa."""
    t = text.strip().lower()
    t = t.replace("yarim soat", "30 daqiqa").replace("bir yarim soat", "90 daqiqa")
    if re.fullmatch(r"\d{1,3}", t):
        return int(t)
    m = DURATION_RE.match(t)
    if not m or not (m.group(1) or m.group(3)):
        return None
    total = 0.0
    if m.group(1):
        total += float(m.group(1).replace(",", ".")) * 60
    if m.group(3):
        total += float(m.group(3))
    return int(total) if total > 0 else None


def allowed(user_id: int) -> bool:
    return not config.ALLOWED_USER_IDS or user_id in config.ALLOWED_USER_IDS


async def _send(msg: Message, outcomes: list[P.Outcome]) -> None:
    for o in outcomes:
        await msg.answer(o.text, reply_markup=o.markup)
        db.add_history(msg.chat.id, "bot", re.sub(r"<[^>]+>", "", o.text)[:300])


# ------------------------------------------------------------ komandalar

@router.message(CommandStart())
async def cmd_start(msg: Message):
    if not allowed(msg.from_user.id):
        return await msg.answer("Kechirasiz, bu bot shaxsiy foydalanish uchun.")
    user = db.ensure_user(msg.chat.id)
    await msg.answer(_help_text(user))


@router.message(Command("yordam", "help"))
async def cmd_help(msg: Message):
    user = db.ensure_user(msg.chat.id)
    await msg.answer(_help_text(user))


@router.message(Command("bugun"))
async def cmd_today(msg: Message):
    user = db.ensure_user(msg.chat.id)
    tzname = user["tz"]
    P.materialize_recurrences(msg.chat.id, tzname)
    lo, hi = T.day_bounds(tzname, 0)
    await msg.answer(P.day_text(msg.chat.id, tzname, lo, hi,
                                f"📅 Bugun, {T.fmt_date(lo, tzname)}"))


@router.message(Command("ertaga"))
async def cmd_tomorrow(msg: Message):
    user = db.ensure_user(msg.chat.id)
    tzname = user["tz"]
    P.materialize_recurrences(msg.chat.id, tzname)
    lo, hi = T.day_bounds(tzname, 1)
    await msg.answer(P.day_text(msg.chat.id, tzname, lo, hi,
                                f"📅 Ertaga, {T.fmt_date(lo, tzname)}"))


@router.message(Command("hafta"))
async def cmd_week(msg: Message):
    user = db.ensure_user(msg.chat.id)
    tzname = user["tz"]
    P.materialize_recurrences(msg.chat.id, tzname, days_ahead=7)
    lo, _ = T.day_bounds(tzname, 0)
    _, hi = T.day_bounds(tzname, 6)
    await msg.answer(P.range_text(msg.chat.id, tzname, lo, hi, "🗓 <b>Yaqin 7 kun</b>"))


@router.message(Command("takroriy"))
async def cmd_recurring(msg: Message):
    db.ensure_user(msg.chat.id)
    text, buttons = P.recurrences_text(msg.chat.id)
    markup = None
    if buttons:
        markup = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=label, callback_data=f"rec:del:{rid}")]
            for rid, label in buttons
        ])
    await msg.answer(text, reply_markup=markup)


@router.message(Command("joylar"))
async def cmd_places(msg: Message):
    db.ensure_user(msg.chat.id)
    text, buttons = P.places_text(msg.chat.id)
    markup = None
    if buttons:
        markup = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=label, callback_data=f"place:del:{pid}")]
            for pid, label in buttons
        ])
    await msg.answer(text, reply_markup=markup)


@router.message(Command("bosh"))
async def cmd_free(msg: Message):
    user = db.ensure_user(msg.chat.id)
    await _send(msg, P.do_free(msg.chat.id, user["tz"], {"duration_min": 30}))


@router.message(Command("vaqt"))
async def cmd_tz(msg: Message):
    user = db.ensure_user(msg.chat.id)
    parts = (msg.text or "").split(maxsplit=1)
    arg = parts[1].strip() if len(parts) > 1 else ""
    if not arg:
        return await msg.answer(
            f"🌍 Vaqt mintaqasi: <b>{user['tz']}</b>\n"
            f"☀️ Ertalabki xulosa: <b>{user['morning_hour']:02d}:{user['morning_minute']:02d}</b>\n"
            f"🕒 Hozir sizda: <b>{T.local_now(user['tz']).strftime('%H:%M')}</b>\n\n"
            f"<i>O'zgartirish: /vaqt Asia/Tashkent  yoki  /vaqt 06:30</i>")
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", arg)
    if m:
        h, mi = int(m.group(1)), int(m.group(2))
        if not (0 <= h < 24 and 0 <= mi < 60):
            return await msg.answer("Vaqt noto'g'ri.")
        db.set_user_field(msg.chat.id, "morning_hour", h)
        db.set_user_field(msg.chat.id, "morning_minute", mi)
        return await msg.answer(f"☀️ Ertalabki xulosa endi <b>{h:02d}:{mi:02d}</b> da keladi.")
    try:
        from zoneinfo import ZoneInfo
        ZoneInfo(arg)
    except Exception:
        return await msg.answer("Bunday vaqt mintaqasi topilmadi. Masalan: Asia/Tashkent")
    db.set_user_field(msg.chat.id, "tz", arg)
    await msg.answer(f"🌍 Vaqt mintaqasi <b>{arg}</b> ga o'zgartirildi.")


# --------------------------------------------------------- matnli xabar

@router.message(F.text)
async def on_text(msg: Message):
    if not allowed(msg.from_user.id):
        return
    tg_id = msg.chat.id
    user = db.ensure_user(tg_id)
    tzname = user["tz"]
    text = (msg.text or "").strip()
    if not text:
        return

    db.add_history(tg_id, "user", text)
    pending = db.get_pending(tg_id)

    # Tezkor yo'l: davomiylik so'ralgan va foydalanuvchi «2 soat» deb javob berdi
    if pending and pending["kind"] == "ask_duration":
        mins = _parse_duration(text)
        if mins:
            db.clear_pending(tg_id)
            action = dict(pending["payload"]["action"])
            action["duration_min"] = mins
            return await _send(msg, P.do_add(tg_id, tzname, action))

    await msg.bot.send_chat_action(tg_id, "typing")

    now_local = T.local_now(tzname)
    context = ai.build_context(
        tzname=tzname,
        now_local=now_local.strftime("%H:%M"),
        today=now_local.strftime("%Y-%m-%d"),
        weekday=T.WEEKDAYS_UZ[now_local.weekday()],
        schedule_text=P.ai_schedule_context(tg_id, tzname),
        pending_text=_pending_context(pending, tzname),
        history=[{"role": h["role"], "text": h["text"]} for h in db.recent_history(tg_id, 6)],
    )
    result = await ai.parse(text, context)
    actions = result.get("actions") or []
    reply = (result.get("reply") or "").strip()

    outcomes: list[P.Outcome] = []
    handled_pending = False

    for action in actions:
        atype = action.get("type")
        if atype == "add":
            outcomes += P.do_add(tg_id, tzname, action)
        elif atype == "add_recurring":
            outcomes += P.do_add_recurring(tg_id, tzname, action)
        elif atype == "cancel":
            outcomes += P.do_cancel(tg_id, tzname, action)
        elif atype == "done":
            outcomes += P.do_done(tg_id, tzname, action)
        elif atype == "reschedule":
            outcomes += P.do_reschedule(tg_id, tzname, action)
        elif atype == "finished":
            outcomes += P.do_finished(tg_id, tzname, action)
        elif atype == "shift":
            outcomes += P.do_shift(tg_id, tzname, action)
        elif atype == "shift_adjust":
            handled_pending = True
            outcomes += _apply_shift_adjust(tg_id, tzname, action, pending)
        elif atype == "set_travel":
            outcomes += P.do_set_travel(tg_id, tzname, action)
        elif atype == "free":
            outcomes += P.do_free(tg_id, tzname, action)
        elif atype == "list":
            outcomes += P.do_list(tg_id, tzname, action)
        elif atype == "clarify":
            outcomes.append(P.Outcome(action.get("question") or "Aniqroq tushuntirasizmi?"))
        # "chat" — pastda reply yuboriladi

    # Kutilayotgan savolga aloqasi bo'lmagan yangi buyruq kelsa, kutishni tozalaymiz
    if pending and not handled_pending and any(
            a.get("type") in {"add", "cancel", "done", "reschedule", "finished",
                              "shift", "add_recurring", "free", "set_travel"}
            for a in actions):
        db.clear_pending(tg_id)

    if not outcomes:
        outcomes = [P.Outcome(reply or "Tushunmadim. Masalan: «ertaga 15:00 da uchrashuv, 1 soat» "
                                       "deb yozib ko'ring.")]
    elif reply and len(outcomes) > 1:
        outcomes.insert(0, P.Outcome(reply))

    await _send(msg, outcomes)


def _pending_context(pending: dict | None, tzname: str) -> str:
    if not pending:
        return ""
    kind = pending["kind"]
    pl = pending["payload"]
    if kind == "ask_duration":
        a = pl["action"]
        return (f"Bot so'radi: «{a.get('title')}» ({a.get('date')} {a.get('time')}) "
                f"qancha davom etadi? Foydalanuvchi javob bersa, to'liq 'add' action qaytar "
                f"(shu sarlavha, sana, vaqt bilan).")
    if kind == "ask_time":
        a = pl["action"]
        return (f"Bot so'radi: «{a.get('title')}» soat nechada? Javob kelsa, to'liq "
                f"'add' action qaytar.")
    if kind == "conflict":
        a = pl["action"]
        return (f"Bot vaqt to'qnashuvi haqida so'radi. Yangi ish: «{a.get('title')}» "
                f"{a.get('date')} {a.get('time')}. Foydalanuvchi qaysi ishni qoldirishni "
                f"aytsa, mos 'cancel' va 'add' action'larni qaytar.")
    if kind == "shift":
        items = pl.get("items", [])
        lst = "; ".join(f"{i['title']} -> {T.fmt_time(int(i['new']), tzname)}" for i in items)
        return (f"Bot kun tartibini {pl.get('delta')} daqiqaga surishni taklif qildi: {lst}. "
                f"Agar foydalanuvchi rozi bo'lsa yoki ba'zi ishlarni surmaslikni aytsa, "
                f"{{'type':'shift_adjust','confirm':true,'exclude':['ish nomi'],"
                f"'minutes':null}} qaytar. Rad etsa confirm:false.")
    return ""


def _apply_shift_adjust(tg_id: int, tzname: str, action: dict,
                        pending: dict | None) -> list[P.Outcome]:
    if not pending or pending["kind"] != "shift":
        return [P.Outcome("Surish taklifi eskirgan. Qaytadan yozing.")]
    items = pending["payload"].get("items", [])
    if not action.get("confirm", True):
        db.clear_pending(tg_id)
        return [P.Outcome("Yaxshi, kun tartibi o'zgarishsiz qoldi.")]

    excludes = action.get("exclude") or []
    delta = action.get("minutes")
    kept = []
    skipped = []
    for it in items:
        if any(P._score(ex, it["title"]) >= 0.55 for ex in excludes):
            skipped.append(it["title"])
            continue
        if delta:
            it = dict(it, new=it["old"] + int(delta) * 60)
        kept.append(it)

    db.clear_pending(tg_id)
    if not kept:
        return [P.Outcome("Hech narsa surilmadi — hammasi o'z vaqtida qoladi.")]
    text = P.apply_shift_plan(tg_id, tzname, kept)
    if skipped:
        text += f"\n\n<i>O'z vaqtida qoldi: {', '.join(skipped)}</i>"
    return [P.Outcome(text)]


# --------------------------------------------------------------- tugmalar

@router.callback_query(F.data.startswith("dur:"))
async def cb_duration(cq: CallbackQuery):
    tg_id = cq.message.chat.id
    user = db.ensure_user(tg_id)
    pending = db.get_pending(tg_id)
    value = cq.data.split(":", 1)[1]
    if value == "cancel":
        db.clear_pending(tg_id)
        await cq.message.edit_text("✖️ Bekor qilindi.")
        return await cq.answer()
    if not pending or pending["kind"] != "ask_duration":
        await cq.answer("Bu savol eskirgan.", show_alert=True)
        return
    db.clear_pending(tg_id)
    action = dict(pending["payload"]["action"])
    action["duration_min"] = int(value)
    await cq.message.edit_reply_markup(reply_markup=None)
    for o in P.do_add(tg_id, user["tz"], action):
        await cq.message.answer(o.text, reply_markup=o.markup)
    await cq.answer()


@router.callback_query(F.data.startswith("conf:"))
async def cb_conflict(cq: CallbackQuery):
    tg_id = cq.message.chat.id
    user = db.ensure_user(tg_id)
    tzname = user["tz"]
    pending = db.get_pending(tg_id)
    if not pending or pending["kind"] != "conflict":
        await cq.answer("Bu savol eskirgan.", show_alert=True)
        return
    choice = cq.data.split(":", 1)[1]
    action = pending["payload"]["action"]
    conflict_ids = pending["payload"].get("conflict_ids", [])
    db.clear_pending(tg_id)
    await cq.message.edit_reply_markup(reply_markup=None)

    title = action.get("title") or "Ish"
    duration = int(action.get("duration_min") or config.DEFAULT_DURATION_MIN)
    start_ts = T.parse_date_time(action["date"], action["time"], tzname)
    location = action.get("location") or ""

    if choice == "skip":
        await cq.message.answer("✖️ Yangi ish qo'shilmadi.")
    elif choice == "keep_both":
        ev = P.create_event(tg_id, tzname, title, start_ts, duration, location)
        await cq.message.answer(
            P.added_text(ev, tzname, "Qo'shdim (vaqtlar ustma-ust)"), reply_markup=kb.event_kb(ev["id"]))
    elif choice == "cancel_old":
        names = []
        for cid in conflict_ids:
            old = db.get_event(cid)
            if old and old["status"] == "active":
                db.update_event(cid, status="cancelled")
                db.rebuild_reminders(cid)
                names.append(old["title"])
        ev = P.create_event(tg_id, tzname, title, start_ts, duration, location)
        note = f"🗑 Bekor qilindi: {', '.join(names)}\n\n" if names else ""
        await cq.message.answer(note + P.added_text(ev, tzname), reply_markup=kb.event_kb(ev["id"]))
    elif choice == "after":
        new_start = P.next_free_slot(tg_id, start_ts, duration)
        ev = P.create_event(tg_id, tzname, title, new_start, duration, location)
        await cq.message.answer(P.added_text(ev, tzname, "Bo'sh vaqtga qo'ydim"),
                                reply_markup=kb.event_kb(ev["id"]))
    await cq.answer()


@router.callback_query(F.data.startswith("shift:"))
async def cb_shift(cq: CallbackQuery):
    tg_id = cq.message.chat.id
    user = db.ensure_user(tg_id)
    pending = db.get_pending(tg_id)
    if not pending or pending["kind"] != "shift":
        await cq.answer("Bu taklif eskirgan.", show_alert=True)
        return
    choice = cq.data.split(":", 1)[1]
    items = pending["payload"].get("items", [])
    db.clear_pending(tg_id)
    await cq.message.edit_reply_markup(reply_markup=None)
    if choice == "no":
        await cq.message.answer("Yaxshi, kun tartibi o'zgarishsiz qoldi.")
    else:
        await cq.message.answer(P.apply_shift_plan(tg_id, user["tz"], items))
    await cq.answer()


@router.callback_query(F.data.startswith("ev:"))
async def cb_event(cq: CallbackQuery):
    tg_id = cq.message.chat.id
    user = db.ensure_user(tg_id)
    tzname = user["tz"]
    parts = cq.data.split(":")
    op, event_id = parts[1], int(parts[2])
    ev = db.get_event(event_id)
    if not ev or ev["tg_id"] != tg_id:
        await cq.answer("Ish topilmadi.", show_alert=True)
        return

    if op == "ack":
        await cq.message.edit_reply_markup(reply_markup=None)
        return await cq.answer("👌")

    if op == "done":
        db.update_event(event_id, status="done")
        db.rebuild_reminders(event_id)
        await cq.message.edit_reply_markup(reply_markup=None)
        await cq.message.answer(f"✅ <b>Bajarildi:</b> {ev['title']}")
        return await cq.answer("Bajarildi")

    if op == "cancel":
        db.update_event(event_id, status="cancelled")
        db.rebuild_reminders(event_id)
        await cq.message.edit_reply_markup(reply_markup=None)
        await cq.message.answer(f"🗑 <b>Bekor qilindi:</b> {ev['title']}")
        return await cq.answer("Bekor qilindi")

    if op == "tomorrow":
        new_start = ev["start_ts"] + 24 * 3600
        db.update_event(event_id, start_ts=new_start, status="active")
        db.rebuild_reminders(event_id)
        await cq.message.answer(
            f"➡️ <b>{ev['title']}</b> ertaga ko'chirildi → "
            f"{T.fmt_date(new_start, tzname)}, "
            f"<b>{T.fmt_range(new_start, ev['duration_min'], tzname)}</b>")
        return await cq.answer("Ertaga ko'chirildi")

    if op == "snooze":
        mins = int(parts[3])
        new_start = ev["start_ts"] + mins * 60
        db.update_event(event_id, start_ts=new_start)
        db.rebuild_reminders(event_id)
        await cq.message.edit_reply_markup(reply_markup=None)
        conflicts = P.find_conflicts(tg_id, new_start, ev["duration_min"], exclude_id=event_id)
        text = (f"⏱ <b>{ev['title']}</b> {T.fmt_duration(mins)} kechiktirildi → "
                f"<b>{T.fmt_range(new_start, ev['duration_min'], tzname)}</b>")
        if conflicts:
            text += "\n\n⚠️ Endi bu vaqtda yana bor:\n" + "\n".join(
                P.event_line(c, tzname, show_status=False) for c in conflicts)
        await cq.message.answer(text, reply_markup=kb.event_kb(event_id))
        return await cq.answer("Kechiktirildi")

    await cq.answer()


@router.callback_query(F.data == "eve:alldone")
async def cb_evening_all(cq: CallbackQuery):
    tg_id = cq.message.chat.id
    user = db.ensure_user(tg_id)
    day_lo, _ = T.day_bounds(user["tz"], 0)
    evs = db.unfinished_today(tg_id, day_lo, T.now_ts())
    for e in evs:
        db.update_event(e["id"], status="done")
        db.rebuild_reminders(e["id"])
    await cq.message.edit_reply_markup(reply_markup=None)
    await cq.message.answer(f"✅ {len(evs)} ta ish bajarildi deb belgilandi. "
                            f"Yaxshi dam oling! 🌙")
    await cq.answer("Belgilandi")


@router.callback_query(F.data.startswith("place:del:"))
async def cb_place_delete(cq: CallbackQuery):
    db.delete_place(int(cq.data.split(":")[2]))
    text, buttons = P.places_text(cq.message.chat.id)
    markup = None
    if buttons:
        markup = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=label, callback_data=f"place:del:{pid}")]
            for pid, label in buttons
        ])
    await cq.message.edit_text(text, reply_markup=markup)
    await cq.answer("O'chirildi")


@router.callback_query(F.data.startswith("rec:del:"))
async def cb_rec_delete(cq: CallbackQuery):
    rec_id = int(cq.data.split(":")[2])
    db.deactivate_recurrence(rec_id)
    text, buttons = P.recurrences_text(cq.message.chat.id)
    markup = None
    if buttons:
        markup = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=label, callback_data=f"rec:del:{rid}")]
            for rid, label in buttons
        ])
    await cq.message.edit_text(text, reply_markup=markup)
    await cq.answer("O'chirildi")
