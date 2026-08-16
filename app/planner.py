"""Reja mantiqi: qo'shish, to'qnashuv, surish, bekor qilish, ko'rsatish.

AI faqat "nima demoqchi"ni aniqlaydi; barcha qaror shu yerda,
deterministik tarzda qabul qilinadi.
"""
import difflib
import re
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Optional

from aiogram.types import InlineKeyboardMarkup

from . import config, db, keyboards as kb, timeutil as T


@dataclass
class Outcome:
    """Botning bitta javobi."""
    text: str
    markup: Optional[InlineKeyboardMarkup] = None
    meta: dict = field(default_factory=dict)


# ----------------------------------------------------------- formatlash

STATUS_MARK = {"active": "•", "done": "✅", "cancelled": "❌"}


def _col(row: sqlite3.Row, name: str, default=0):
    """Ustun bo'lmasa ham xato bermaydigan o'qish."""
    try:
        v = row[name]
    except (IndexError, KeyError):
        return default
    return default if v is None else v


def event_line(ev: sqlite3.Row, tzname: str, show_status: bool = True) -> str:
    mark = STATUS_MARK.get(ev["status"], "•") if show_status else "•"
    rng = T.fmt_range(ev["start_ts"], ev["duration_min"], tzname)
    title = ev["title"]
    if ev["location"]:
        title += f" ({ev['location']})"
    if ev["status"] == "cancelled":
        title = f"~{title}~"
    rec = " 🔁" if ev["recurrence_id"] else ""
    travel = _col(ev, "travel_min")
    trip = f" 🚶{T.fmt_time(ev['start_ts'] - travel * 60, tzname)} da chiqing" if travel else ""
    return f"{mark} <b>{rng}</b> — {title}{rec}{trip}"


def day_text(tg_id: int, tzname: str, ts_from: int, ts_to: int,
             header: str, include_cancelled: bool = False) -> str:
    statuses = ("active", "done", "cancelled") if include_cancelled else ("active", "done")
    evs = db.events_between(tg_id, ts_from, ts_to, statuses)
    if not evs:
        return f"<b>{header}</b>\n\nBu kunga reja yo'q. Bo'sh kun 🙂"
    lines = [f"<b>{header}</b>", ""]
    lines += [event_line(e, tzname) for e in evs]
    total = sum(e["duration_min"] for e in evs if e["status"] == "active")
    if total:
        lines += ["", f"<i>Jami band vaqt: {T.fmt_duration(total)}</i>"]
    return "\n".join(lines)


def range_text(tg_id: int, tzname: str, ts_from: int, ts_to: int, header: str) -> str:
    evs = db.events_between(tg_id, ts_from, ts_to, ("active", "done"))
    if not evs:
        return f"<b>{header}</b>\n\nReja yo'q."
    lines = [f"<b>{header}</b>"]
    current_day = None
    for e in evs:
        key = T.date_key(e["start_ts"], tzname)
        if key != current_day:
            current_day = key
            label = T.relative_day_label(e["start_ts"], tzname)
            date_part = T.fmt_date(e["start_ts"], tzname)
            head = label if label == date_part else f"{label}, {date_part}"
            lines += ["", f"📅 <u>{head}</u>"]
        lines.append(event_line(e, tzname))
    return "\n".join(lines)


def ai_schedule_context(tg_id: int, tzname: str) -> str:
    """AI uchun qisqacha kun tartibi (bugundan 7 kun oldinga)."""
    start, _ = T.day_bounds(tzname, 0)
    _, end = T.day_bounds(tzname, 7)
    evs = db.events_between(tg_id, start, end, ("active", "done"))
    if not evs:
        return "(hozircha hech qanday reja yo'q)"
    out = []
    for e in evs:
        d = T.to_local(e["start_ts"], tzname)
        end_l = d + timedelta(minutes=e["duration_min"])
        st = "" if e["status"] == "active" else f" [{e['status']}]"
        loc = f", joy: {e['location']}" if e["location"] else ""
        tr = f", yo'l: {_col(e, 'travel_min')} daq" if _col(e, "travel_min") else ""
        out.append(
            f"- id={e['id']} {d.strftime('%Y-%m-%d %H:%M')}-{end_l.strftime('%H:%M')} "
            f"{e['title']}{loc}{tr}{st}"
        )
    recs = db.active_recurrences(tg_id)
    for r in recs:
        rule = "har kuni" if r["rule"] == "daily" else f"haftaning {r['weekdays']} kunlari"
        out.append(f"- (takroriy) {r['time_hhmm']} {r['title']} — {rule}")
    places = db.all_places(tg_id)
    if places:
        out.append("Ma'lum joylar va yo'l vaqti: " + ", ".join(
            f"{p['name']}={p['travel_min']} daq" for p in places))
    return "\n".join(out)


# ------------------------------------------------------------- qidiruv

_SUFFIXES = ("larga", "lardan", "ларда", "ga", "ka", "qa", "da", "dan", "ni", "ning",
             "im", "ing", "si", "i", "lar")


def _norm(s: str) -> str:
    s = (s or "").lower().strip()
    s = re.sub(r"[^\w\s']", " ", s, flags=re.U)
    return re.sub(r"\s+", " ", s).strip()


def _stem(w: str) -> str:
    for suf in sorted(_SUFFIXES, key=len, reverse=True):
        if len(w) > len(suf) + 2 and w.endswith(suf):
            return w[: -len(suf)]
    return w


def _score(needle: str, hay: str) -> float:
    n, h = _norm(needle), _norm(hay)
    if not n or not h:
        return 0.0
    if n in h or h in n:
        return 1.0
    nt = {_stem(w) for w in n.split()}
    ht = {_stem(w) for w in h.split()}
    if nt & ht:
        return 0.85 + 0.05 * len(nt & ht)
    return difflib.SequenceMatcher(None, n, h).ratio()


def find_event(tg_id: int, match: str, date_str: Optional[str], tzname: str,
               statuses: tuple = ("active",)) -> Optional[sqlite3.Row]:
    """Nomi bo'yicha eng mos hodisani topadi."""
    if date_str:
        lo, hi = T.day_bounds_for_date(date_str, tzname)
    else:
        lo, _ = T.day_bounds(tzname, -1)
        _, hi = T.day_bounds(tzname, 14)
    evs = [e for e in db.search_events(tg_id, lo, hi) if e["status"] in statuses]
    if not evs:
        return None
    if not match:
        now = T.now_ts()
        future = [e for e in evs if e["start_ts"] >= now]
        return future[0] if future else evs[-1]
    best, best_s = None, 0.0
    for e in evs:
        s = _score(match, e["title"] + " " + (e["location"] or ""))
        if s > best_s:
            best, best_s = e, s
    return best if best_s >= 0.55 else None


# ---------------------------------------------------------- to'qnashuv

def overlaps(a_start: int, a_dur: int, b_start: int, b_dur: int) -> bool:
    a_end = a_start + a_dur * 60
    b_end = b_start + b_dur * 60
    return a_start < b_end and b_start < a_end


def find_conflicts(tg_id: int, start_ts: int, duration_min: int,
                   exclude_id: Optional[int] = None) -> list[sqlite3.Row]:
    lo = start_ts - 24 * 3600
    hi = start_ts + 24 * 3600
    out = []
    for e in db.search_events(tg_id, lo, hi):
        if e["status"] != "active" or e["id"] == exclude_id:
            continue
        if overlaps(start_ts, duration_min, e["start_ts"], e["duration_min"]):
            out.append(e)
    return out


# ---------------------------------------------------------- yo'l vaqti

def lookup_travel(tg_id: int, location: str, title: str = "") -> int:
    """Saqlangan joylardan yo'l vaqtini topadi."""
    if not location and not title:
        return 0
    best, best_s = 0, 0.0
    for p in db.all_places(tg_id):
        for cand in (location, title):
            if not cand:
                continue
            s = _score(p["name"], cand)
            if s > best_s:
                best, best_s = p["travel_min"], s
    return best if best_s >= 0.7 else 0


def do_set_travel(tg_id: int, tzname: str, action: dict) -> list[Outcome]:
    name = (action.get("location") or "").strip()
    minutes = action.get("minutes")
    if not name or not minutes:
        return [Outcome("Qaysi joyga qancha vaqt ketishini ayting. "
                        "Masalan: «kinoteatrga borish 30 daqiqa».")]
    minutes = int(minutes)
    db.set_place(tg_id, name, minutes)
    # Kelajakdagi shu joydagi ishlarga darhol qo'llaymiz
    updated = 0
    for e in db.active_events_after(tg_id, T.now_ts()):
        if _score(name, (e["location"] or "") + " " + e["title"]) >= 0.7:
            db.update_event(e["id"], travel_min=minutes)
            db.rebuild_reminders(e["id"])
            updated += 1
    extra = f"\n\n<i>{updated} ta rejangizga qo'llandi.</i>" if updated else ""
    return [Outcome(
        f"🚶 <b>Eslab qoldim:</b> «{name}» ga borish — {T.fmt_duration(minutes)}.\n"
        f"Endi shu joyga bog'liq ishlardan oldin «chiqish vaqti» ni ham eslataman.{extra}"
    )]


def travel_warnings(tg_id: int, ev: sqlite3.Row, tzname: str) -> list[str]:
    """Ketma-ket ishlar orasida yo'lga vaqt yetadimi — tekshiradi."""
    warns = []
    travel = _col(ev, "travel_min")
    day_lo, day_hi = T.day_bounds(tzname, 0, ref=T.to_local(ev["start_ts"], tzname))
    others = [e for e in db.events_between(tg_id, day_lo, day_hi, ("active",))
              if e["id"] != ev["id"]]

    if travel:
        prev = [e for e in others if e["start_ts"] + e["duration_min"] * 60 <= ev["start_ts"]]
        if prev:
            p = max(prev, key=lambda e: e["start_ts"] + e["duration_min"] * 60)
            p_end = p["start_ts"] + p["duration_min"] * 60
            gap = int((ev["start_ts"] - p_end) / 60)
            if gap < travel:
                warns.append(
                    f"⚠️ «{p['title']}» {T.fmt_time(p_end, tzname)} da tugaydi, "
                    f"«{ev['title']}» ga yo'l {T.fmt_duration(travel)} — "
                    f"{T.fmt_duration(travel - gap)} yetishmaydi."
                )

    ev_end = ev["start_ts"] + ev["duration_min"] * 60
    nxt = [e for e in others if e["start_ts"] >= ev_end and _col(e, "travel_min")]
    if nxt:
        n = min(nxt, key=lambda e: e["start_ts"])
        gap = int((n["start_ts"] - ev_end) / 60)
        n_travel = _col(n, "travel_min")
        if gap < n_travel:
            warns.append(
                f"⚠️ Bundan keyin «{n['title']}» bor, unga yo'l {T.fmt_duration(n_travel)} — "
                f"{T.fmt_duration(n_travel - gap)} yetishmaydi."
            )
    return warns


# ------------------------------------------------------ bo'sh vaqt

def busy_intervals(tg_id: int, day_lo: int, day_hi: int) -> list[tuple[int, int]]:
    """Kun ichidagi band oraliqlar (yo'l vaqti bilan birga)."""
    out = []
    for e in db.events_between(tg_id, day_lo - 12 * 3600, day_hi, ("active",)):
        start = e["start_ts"] - _col(e, "travel_min") * 60
        end = e["start_ts"] + e["duration_min"] * 60
        if end > day_lo:
            out.append((max(start, day_lo - 12 * 3600), end))
    out.sort()
    merged: list[list[int]] = []
    for s, e in out:
        if merged and s <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    return [(a, b) for a, b in merged]


def free_slots(tg_id: int, tzname: str, date_str: str | None,
               min_duration: int = 30) -> tuple[list[tuple[int, int]], int, int]:
    if date_str:
        day_lo, day_hi = T.day_bounds_for_date(date_str, tzname)
    else:
        day_lo, day_hi = T.day_bounds(tzname, 0)
    window_start = day_lo + config.DAY_START_HOUR * 3600
    window_end = day_lo + config.DAY_END_HOUR * 3600
    now = T.now_ts()
    if day_lo <= now < day_hi:
        window_start = max(window_start, ((now // 300) + 1) * 300)  # 5 daq. yaxlitlash

    slots = []
    cursor = window_start
    for s, e in busy_intervals(tg_id, day_lo, day_hi):
        if e <= cursor:
            continue
        if s > cursor:
            gap_end = min(s, window_end)
            if gap_end - cursor >= min_duration * 60:
                slots.append((cursor, gap_end))
        cursor = max(cursor, e)
        if cursor >= window_end:
            break
    if cursor < window_end and window_end - cursor >= min_duration * 60:
        slots.append((cursor, window_end))
    return slots, day_lo, day_hi


def do_free(tg_id: int, tzname: str, action: dict) -> list[Outcome]:
    min_dur = int(action.get("duration_min") or 30)
    date_str = action.get("date")
    slots, day_lo, _ = free_slots(tg_id, tzname, date_str, min_dur)
    label = T.relative_day_label(day_lo, tzname)
    date_part = T.fmt_date(day_lo, tzname)
    head = label if label == date_part else f"{label}, {date_part}"
    if not slots:
        return [Outcome(f"🔍 <b>{head}</b>\n\n{T.fmt_duration(min_dur)} lik bo'sh vaqt yo'q — "
                        f"kun to'la band.")]
    lines = [f"🟢 <b>{head} — bo'sh vaqtlaringiz</b>", ""]
    for s, e in slots:
        mins = int((e - s) / 60)
        lines.append(f"• <b>{T.fmt_time(s, tzname)}–{T.fmt_time(e, tzname)}</b> "
                     f"({T.fmt_duration(mins)})")
    total = sum(int((e - s) / 60) for s, e in slots)
    lines += ["", f"<i>Jami {T.fmt_duration(total)} bo'sh.</i>"]
    return [Outcome("\n".join(lines))]


def next_free_slot(tg_id: int, after_ts: int, duration_min: int) -> int:
    """Berilgan vaqtdan keyingi eng yaqin bo'sh oraliqni topadi."""
    candidate = after_ts
    for _ in range(50):
        conf = find_conflicts(tg_id, candidate, duration_min)
        if not conf:
            return candidate
        latest_end = max(c["start_ts"] + c["duration_min"] * 60 for c in conf)
        candidate = latest_end
    return candidate


# ------------------------------------------------------------ amallar

def create_event(tg_id: int, tzname: str, title: str, start_ts: int,
                 duration_min: int, location: str = "",
                 travel_min: int | None = None) -> sqlite3.Row:
    if travel_min is None:
        travel_min = lookup_travel(tg_id, location, title)
    eid = db.add_event(tg_id, title, start_ts, duration_min, location,
                       travel_min=int(travel_min or 0))
    db.rebuild_reminders(eid)
    return db.get_event(eid)


def added_text(ev: sqlite3.Row, tzname: str, prefix: str = "Qo'shdim") -> str:
    label = T.relative_day_label(ev["start_ts"], tzname)
    date_part = T.fmt_date(ev["start_ts"], tzname)
    head = label if label == date_part else f"{label} ({date_part})"
    rng = T.fmt_range(ev["start_ts"], ev["duration_min"], tzname)
    loc = f"\n📍 {ev['location']}" if ev["location"] else ""
    now = T.now_ts()
    hints = []
    if ev["start_ts"] - 60 * 60 > now:
        hints.append("1 soat oldin")
    if ev["start_ts"] - 10 * 60 > now:
        hints.append("10 daqiqa oldin")
    travel = _col(ev, "travel_min")
    if travel:
        hints.append("uydan chiqish vaqtida")
    hint = f"\n🔔 Eslataman: {', '.join(hints)}" if hints else \
        "\n⚠️ Vaqt yaqin — eslatmaga ulgurmasligim mumkin."
    trip = (f"\n🚶 Yo'l {T.fmt_duration(travel)} — "
            f"<b>{T.fmt_time(ev['start_ts'] - travel * 60, tzname)}</b> da chiqing") if travel else ""
    return (f"✅ <b>{prefix}</b>\n\n<b>{ev['title']}</b>{loc}\n"
            f"📅 {head}\n🕒 {rng} ({T.fmt_duration(ev['duration_min'])}){trip}{hint}")


def do_add(tg_id: int, tzname: str, action: dict) -> list[Outcome]:
    title = (action.get("title") or "").strip() or "Ish"
    location = (action.get("location") or "").strip()
    date_str = action.get("date")
    time_str = action.get("time")
    duration = action.get("duration_min")

    if not time_str:
        db.set_pending(tg_id, "ask_time", {"action": action})
        return [Outcome(f"«{title}» ni qo'shaman — soat nechada bo'ladi?")]

    if not date_str:
        date_str = T.local_now(tzname).strftime("%Y-%m-%d")

    try:
        start_ts = T.parse_date_time(date_str, time_str, tzname)
    except ValueError:
        return [Outcome("Vaqtni tushunmadim. Masalan: «ertaga 15:00 da uchrashuv» deb yozing.")]

    # Vaqt o'tib ketgan bo'lsa va sana bugungi bo'lsa — ertangi kun demoqchimikan?
    if start_ts < T.now_ts() - 12 * 3600:
        pass  # o'tgan vaqtga ham yozishga ruxsat (masalan, "bugun 9 da qilgan edim")

    if not duration:
        pend = dict(action)
        pend["date"] = date_str
        pend["time"] = time_str
        db.set_pending(tg_id, "ask_duration", {"action": pend})
        return [Outcome(
            f"«{title}» — {time_str} da. Bu ish qancha davom etadi?",
            kb.duration_kb(),
        )]

    duration = max(5, int(duration))
    conflicts = find_conflicts(tg_id, start_ts, duration)
    if conflicts:
        pend = dict(action)
        pend.update({"date": date_str, "time": time_str, "duration_min": duration})
        db.set_pending(tg_id, "conflict", {
            "action": pend,
            "conflict_ids": [c["id"] for c in conflicts],
        })
        lines = ["⚠️ <b>Bu vaqtda boshqa ishingiz bor:</b>", ""]
        for c in conflicts:
            lines.append(event_line(c, tzname, show_status=False))
        lines += ["", "Yangi ish:",
                  f"• <b>{T.fmt_range(start_ts, duration, tzname)}</b> — {title}",
                  "", "Nima qilay?"]
        return [Outcome("\n".join(lines), kb.conflict_kb())]

    travel = action.get("travel_min")
    if travel:
        db.set_place(tg_id, location or title, int(travel))
    ev = create_event(tg_id, tzname, title, start_ts, duration, location,
                      travel_min=int(travel) if travel else None)
    text = added_text(ev, tzname)
    warns = travel_warnings(tg_id, ev, tzname)
    if warns:
        text += "\n\n" + "\n".join(warns)
    return [Outcome(text, kb.event_kb(ev["id"]))]


def do_add_recurring(tg_id: int, tzname: str, action: dict) -> list[Outcome]:
    title = (action.get("title") or "Ish").strip()
    time_hhmm = action.get("time")
    if not time_hhmm:
        return [Outcome(f"«{title}» takroriy ish uchun soatni ayting (masalan 07:00).")]
    duration = int(action.get("duration_min") or config.DEFAULT_DURATION_MIN)
    rule = action.get("rule") or "daily"
    weekdays = action.get("weekdays") or []
    wd = ",".join(str(int(w)) for w in weekdays) if rule == "weekly" else ""
    rec_id = db.add_recurrence(tg_id, title, time_hhmm, duration, rule, wd,
                               action.get("location") or "")
    materialize_recurrences(tg_id, tzname)
    if rule == "daily":
        when = "har kuni"
    else:
        names = [T.WEEKDAYS_UZ[int(w)] for w in weekdays] if weekdays else []
        when = "har " + ", ".join(names).lower() if names else "har hafta"
    return [Outcome(
        f"🔁 <b>Takroriy ish qo'shildi</b>\n\n<b>{title}</b>\n"
        f"🕒 {when} soat {time_hhmm} ({T.fmt_duration(duration)})\n\n"
        f"<i>O'chirish uchun: /takroriy</i>",
        meta={"recurrence_id": rec_id},
    )]


def do_cancel(tg_id: int, tzname: str, action: dict) -> list[Outcome]:
    ev = find_event(tg_id, action.get("match", ""), action.get("date"), tzname)
    if not ev:
        return [Outcome("Qaysi ishni bekor qilay? Topolmadim — nomini aniqroq yozing.")]
    db.update_event(ev["id"], status="cancelled")
    db.rebuild_reminders(ev["id"])
    return [Outcome(f"🗑 <b>Bekor qilindi:</b> {ev['title']} "
                    f"({T.fmt_range(ev['start_ts'], ev['duration_min'], tzname)})")]


def do_done(tg_id: int, tzname: str, action: dict) -> list[Outcome]:
    ev = find_event(tg_id, action.get("match", ""), action.get("date"), tzname)
    if not ev:
        return [Outcome("Qaysi ishni bajardingiz? Topolmadim.")]
    db.update_event(ev["id"], status="done")
    db.rebuild_reminders(ev["id"])
    return [Outcome(f"✅ <b>Bajarildi:</b> {ev['title']}")]


def do_reschedule(tg_id: int, tzname: str, action: dict) -> list[Outcome]:
    ev = find_event(tg_id, action.get("match", ""), action.get("date"), tzname)
    if not ev:
        return [Outcome("Qaysi ishni ko'chiray? Topolmadim.")]
    new_date = action.get("new_date") or T.date_key(ev["start_ts"], tzname)
    new_time = action.get("new_time")
    duration = int(action.get("new_duration_min") or ev["duration_min"])
    if not new_time:
        db.update_event(ev["id"], duration_min=duration)
        db.rebuild_reminders(ev["id"])
        fresh = db.get_event(ev["id"])
        return [Outcome(added_text(fresh, tzname, "Yangilandi"), kb.event_kb(ev["id"]))]
    try:
        new_start = T.parse_date_time(new_date, new_time, tzname)
    except ValueError:
        return [Outcome("Yangi vaqtni tushunmadim.")]

    conflicts = find_conflicts(tg_id, new_start, duration, exclude_id=ev["id"])
    old_range = T.fmt_range(ev["start_ts"], ev["duration_min"], tzname)
    db.update_event(ev["id"], start_ts=new_start, duration_min=duration)
    db.rebuild_reminders(ev["id"])
    fresh = db.get_event(ev["id"])
    text = (f"🔀 <b>Ko'chirildi:</b> {ev['title']}\n"
            f"{old_range} → <b>{T.fmt_range(new_start, duration, tzname)}</b>")
    if conflicts:
        text += "\n\n⚠️ Diqqat, bu vaqtda yana bor:\n" + "\n".join(
            event_line(c, tzname, show_status=False) for c in conflicts)
    return [Outcome(text, kb.event_kb(fresh["id"]))]


# ------------------------------------------------- kun tartibini surish

def build_shift_plan(tg_id: int, tzname: str, delta_min: int, after_ts: int,
                     day_limit_ts: Optional[int] = None,
                     exclude_ids: tuple = ()) -> list[dict]:
    """after_ts dan keyingi faol ishlarni delta_min ga suradi (reja tuzadi)."""
    if day_limit_ts is None:
        _, day_limit_ts = T.day_bounds(tzname, 0, ref=T.to_local(after_ts, tzname))
    items = []
    for e in db.active_events_after(tg_id, after_ts):
        if e["id"] in exclude_ids or e["start_ts"] >= day_limit_ts:
            continue
        items.append({
            "id": e["id"],
            "title": e["title"],
            "old": e["start_ts"],
            "new": e["start_ts"] + delta_min * 60,
            "dur": e["duration_min"],
        })
    return items


def shift_proposal_text(items: list[dict], delta_min: int, tzname: str,
                        prefix: str = "") -> str:
    direction = "kechroqqa" if delta_min > 0 else "oldinroqqa"
    head = f"{prefix}\n\n" if prefix else ""
    lines = [f"{head}🔄 <b>Quyidagi ishlarni {T.fmt_duration(abs(delta_min))} "
             f"{direction} suray:</b>", ""]
    for it in items:
        lines.append(
            f"• {it['title']}\n   <s>{T.fmt_range(it['old'], it['dur'], tzname)}</s>"
            f" → <b>{T.fmt_range(it['new'], it['dur'], tzname)}</b>"
        )
    lines += ["", "<i>Maʼqulmi? Tasdiqlang yoki matn bilan tuzating "
              "(masalan: «uchrashuvni surma, u o'z vaqtida»).</i>"]
    return "\n".join(lines)


def apply_shift_plan(tg_id: int, tzname: str, items: list[dict]) -> str:
    applied = []
    for it in items:
        ev = db.get_event(it["id"])
        if not ev or ev["status"] != "active":
            continue
        db.update_event(it["id"], start_ts=int(it["new"]))
        db.rebuild_reminders(it["id"])
        applied.append(it)
    if not applied:
        return "O'zgartiradigan ish qolmadi."
    lines = ["✅ <b>Kun tartibi yangilandi:</b>", ""]
    for it in applied:
        lines.append(f"• {it['title']} — <b>{T.fmt_range(int(it['new']), it['dur'], tzname)}</b>")
    return "\n".join(lines)


def do_finished(tg_id: int, tzname: str, action: dict) -> list[Outcome]:
    date_str = action.get("date") or T.local_now(tzname).strftime("%Y-%m-%d")
    ev = find_event(tg_id, action.get("match", ""), date_str, tzname,
                    statuses=("active", "done"))
    at = action.get("at")
    if at:
        try:
            actual_end = T.parse_date_time(date_str, at, tzname)
        except ValueError:
            actual_end = T.now_ts()
    else:
        actual_end = T.now_ts()

    if not ev:
        return [Outcome("Qaysi ish tugadi? Nomini aniqroq yozsangiz, kun tartibini "
                        "moslashtiraman.")]

    planned_end = ev["start_ts"] + ev["duration_min"] * 60
    delta_min = int(round((actual_end - planned_end) / 60.0))

    # Hodisani bajarildi deb belgilaymiz va haqiqiy davomiylikni yozamiz
    new_dur = max(5, int(round((actual_end - ev["start_ts"]) / 60.0)))
    db.update_event(ev["id"], status="done", duration_min=new_dur)
    db.rebuild_reminders(ev["id"])

    if abs(delta_min) < 5:
        return [Outcome(f"✅ <b>{ev['title']}</b> — o'z vaqtida tugadi. "
                        f"Kun tartibi o'zgarishsiz qoldi.")]

    items = build_shift_plan(tg_id, tzname, delta_min, actual_end,
                            exclude_ids=(ev["id"],))
    if not items:
        word = "kechikdingiz" if delta_min > 0 else "erta tugatdingiz"
        return [Outcome(f"✅ <b>{ev['title']}</b> tugadi "
                        f"({T.fmt_duration(abs(delta_min))} {word}).\n"
                        f"Bugun boshqa reja qolmadi.")]

    db.set_pending(tg_id, "shift", {"items": items, "delta": delta_min})
    prefix = (f"✅ <b>{ev['title']}</b> tugadi — "
              f"rejadagidan {T.fmt_duration(abs(delta_min))} "
              f"{'kech' if delta_min > 0 else 'erta'}.")
    return [Outcome(shift_proposal_text(items, delta_min, tzname, prefix), kb.shift_kb())]


def do_shift(tg_id: int, tzname: str, action: dict) -> list[Outcome]:
    delta = int(action.get("minutes") or 0)
    if delta == 0:
        return [Outcome("Necha daqiqaga suray?")]
    date_str = action.get("date") or T.local_now(tzname).strftime("%Y-%m-%d")
    after_time = action.get("after_time")
    if after_time:
        try:
            after_ts = T.parse_date_time(date_str, after_time, tzname)
        except ValueError:
            after_ts = T.now_ts()
    else:
        after_ts = T.now_ts()
    _, day_end = T.day_bounds_for_date(date_str, tzname)
    items = build_shift_plan(tg_id, tzname, delta, after_ts, day_limit_ts=day_end)
    if not items:
        return [Outcome("Suriladigan ish topilmadi.")]
    db.set_pending(tg_id, "shift", {"items": items, "delta": delta})
    return [Outcome(shift_proposal_text(items, delta, tzname), kb.shift_kb())]


def do_list(tg_id: int, tzname: str, action: dict) -> list[Outcome]:
    rng = (action.get("range") or "day").lower()
    date_str = action.get("date")
    if rng == "week":
        lo, _ = T.day_bounds(tzname, 0)
        _, hi = T.day_bounds(tzname, 6)
        return [Outcome(range_text(tg_id, tzname, lo, hi, "🗓 Yaqin 7 kun"))]
    if date_str:
        lo, hi = T.day_bounds_for_date(date_str, tzname)
        label = T.relative_day_label(lo, tzname)
        date_part = T.fmt_date(lo, tzname)
        head = f"📅 {label}" if label == date_part else f"📅 {label}, {date_part}"
    else:
        lo, hi = T.day_bounds(tzname, 0)
        head = f"📅 Bugun, {T.fmt_date(lo, tzname)}"
    return [Outcome(day_text(tg_id, tzname, lo, hi, head))]


# ------------------------------------------------------- takroriy ishlar

def materialize_recurrences(tg_id: int, tzname: str, days_ahead: int = 3) -> int:
    """Takroriy ishlardan yaqin kunlar uchun haqiqiy hodisalar yaratadi."""
    created = 0
    now = T.now_ts()
    for rec in db.active_recurrences(tg_id):
        try:
            hh, mm = [int(p) for p in rec["time_hhmm"].split(":")]
        except ValueError:
            continue
        wdays = {int(w) for w in rec["weekdays"].split(",") if w.strip().isdigit()}
        for off in range(0, days_ahead + 1):
            d_local = (T.local_now(tzname) + timedelta(days=off)).replace(
                hour=hh, minute=mm, second=0, microsecond=0)
            if rec["rule"] == "weekly" and wdays and d_local.weekday() not in wdays:
                continue
            start_ts = int(d_local.timestamp())
            if start_ts < now - 300:
                continue
            day_lo, day_hi = T.day_bounds(tzname, off)
            if db.recurrence_event_exists(rec["id"], day_lo, day_hi):
                continue
            eid = db.add_event(tg_id, rec["title"], start_ts, rec["duration_min"],
                               rec["location"] or "", origin="recurring",
                               recurrence_id=rec["id"])
            db.rebuild_reminders(eid)
            created += 1
    return created


def recurrences_text(tg_id: int) -> tuple[str, list[tuple[int, str]]]:
    recs = db.active_recurrences(tg_id)
    if not recs:
        return "Takroriy ishlar yo'q.\n\n<i>Masalan: «har dushanba va payshanba 07:00 da sport, 1 soat»</i>", []
    lines = ["🔁 <b>Takroriy ishlar</b>", ""]
    buttons = []
    for r in recs:
        if r["rule"] == "daily":
            when = "har kuni"
        else:
            names = [T.WEEKDAYS_UZ[int(w)] for w in r["weekdays"].split(",")
                     if w.strip().isdigit()]
            when = "har " + ", ".join(names).lower() if names else "har hafta"
        lines.append(f"• <b>{r['time_hhmm']}</b> — {r['title']} ({when}, "
                     f"{T.fmt_duration(r['duration_min'])})")
        buttons.append((r["id"], f"🗑 {r['title']} ({r['time_hhmm']})"))
    return "\n".join(lines), buttons


# ----------------------------------------------------- ertalabki xulosa

def morning_text(tg_id: int, tzname: str) -> str:
    lo, hi = T.day_bounds(tzname, 0)
    evs = db.events_between(tg_id, lo, hi, ("active",))
    date_head = T.fmt_date(lo, tzname)
    if not evs:
        return (f"☀️ <b>Xayrli tong!</b>\n\n📅 {date_head}\n\n"
                f"Bugunga reja yo'q. Nima qilishingiz kerakligini yozib qo'ying.")
    lines = [f"☀️ <b>Xayrli tong!</b>", "", f"📅 <b>{date_head}</b> — bugungi kun tartibi:", ""]
    for e in evs:
        loc = f" 📍{e['location']}" if e["location"] else ""
        rec = " 🔁" if e["recurrence_id"] else ""
        lines.append(f"🕒 <b>{T.fmt_range(e['start_ts'], e['duration_min'], tzname)}</b> — "
                     f"{e['title']}{loc}{rec}")
    total = sum(e["duration_min"] for e in evs)
    first = evs[0]
    first_travel = _col(first, "travel_min")
    if first_travel:
        out_at = T.fmt_time(first["start_ts"] - first_travel * 60, tzname)
        tail = f"Birinchisi — {T.fmt_time(first['start_ts'], tzname)} da, uydan {out_at} da chiqing."
    else:
        tail = f"Birinchisi — {T.fmt_time(first['start_ts'], tzname)} da."
    lines += ["", f"<i>Jami {len(evs)} ta ish, {T.fmt_duration(total)}. {tail}</i>"]
    slots, _, _ = free_slots(tg_id, tzname, None, 60)
    if slots:
        pretty = ", ".join(f"{T.fmt_time(s, tzname)}–{T.fmt_time(e, tzname)}"
                           for s, e in slots[:3])
        lines.append(f"<i>🟢 Bo'sh: {pretty}</i>")
    return "\n".join(lines)


# --------------------------------------------------- kechqurungi so'rov

def evening_check(tg_id: int, tzname: str) -> tuple[str, list[sqlite3.Row]] | None:
    """Bugun tugagan, lekin belgilanmagan ishlar ro'yxati."""
    day_lo, _ = T.day_bounds(tzname, 0)
    pending_evs = db.unfinished_today(tg_id, day_lo, T.now_ts())
    if not pending_evs:
        return None
    lines = ["🌙 <b>Kun yakuni</b>", "",
             f"Bugungi {len(pending_evs)} ta ish belgilanmadi — bajardingizmi?", ""]
    for e in pending_evs:
        lines.append(f"• <b>{T.fmt_range(e['start_ts'], e['duration_min'], tzname)}</b> "
                     f"— {e['title']}")
    lines += ["", "<i>Har biri uchun tugmani bosing yoki matn bilan yozing.</i>"]
    return "\n".join(lines), pending_evs


def places_text(tg_id: int) -> tuple[str, list[tuple[int, str]]]:
    places = db.all_places(tg_id)
    if not places:
        return ("🚶 Saqlangan joylar yo'q.\n\n"
                "<i>Masalan: «kinoteatrga borish 30 daqiqa» deb yozing — "
                "keyin o'sha joyga bog'liq ishlardan oldin chiqish vaqtini eslataman.</i>", [])
    lines = ["🚶 <b>Joylar va yo'l vaqti</b>", ""]
    buttons = []
    for p in places:
        lines.append(f"• <b>{p['name']}</b> — {T.fmt_duration(p['travel_min'])}")
        buttons.append((p["id"], f"🗑 {p['name']}"))
    return "\n".join(lines), buttons
