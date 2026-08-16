"""Vaqt bilan ishlash yordamchilari. Bazada UTC epoch, ekranda mahalliy vaqt."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

WEEKDAYS_UZ = ["Dushanba", "Seshanba", "Chorshanba", "Payshanba",
               "Juma", "Shanba", "Yakshanba"]
MONTHS_UZ = ["yanvar", "fevral", "mart", "aprel", "may", "iyun",
             "iyul", "avgust", "sentabr", "oktabr", "noyabr", "dekabr"]


def tz(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except Exception:
        return ZoneInfo("UTC")


def now_ts() -> int:
    return int(datetime.now(tz("UTC")).timestamp())


def local_now(tzname: str) -> datetime:
    return datetime.now(tz(tzname))


def to_local(ts: int, tzname: str) -> datetime:
    return datetime.fromtimestamp(ts, tz(tzname))


def local_to_ts(dt_local: datetime, tzname: str) -> int:
    """Naive datetime'ni mahalliy vaqt deb qabul qilib, UTC epoch qaytaradi."""
    if dt_local.tzinfo is None:
        dt_local = dt_local.replace(tzinfo=tz(tzname))
    return int(dt_local.timestamp())


def parse_date_time(date_str: str, time_str: str, tzname: str) -> int:
    """'2026-08-16' + '13:00' -> UTC epoch."""
    dt = datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M")
    return local_to_ts(dt, tzname)


def day_bounds(tzname: str, day_offset: int = 0, ref: datetime | None = None) -> tuple[int, int]:
    """Kunning boshi va oxiri (UTC epoch)."""
    base = ref or local_now(tzname)
    start_local = (base + timedelta(days=day_offset)).replace(
        hour=0, minute=0, second=0, microsecond=0)
    end_local = start_local + timedelta(days=1)
    return int(start_local.timestamp()), int(end_local.timestamp())


def day_bounds_for_date(date_str: str, tzname: str) -> tuple[int, int]:
    d = datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=tz(tzname))
    return int(d.timestamp()), int((d + timedelta(days=1)).timestamp())


def fmt_time(ts: int, tzname: str) -> str:
    return to_local(ts, tzname).strftime("%H:%M")


def fmt_range(start_ts: int, duration_min: int, tzname: str) -> str:
    s = to_local(start_ts, tzname)
    e = s + timedelta(minutes=duration_min)
    return f"{s.strftime('%H:%M')}–{e.strftime('%H:%M')}"


def fmt_date(ts: int, tzname: str) -> str:
    d = to_local(ts, tzname)
    return f"{d.day}-{MONTHS_UZ[d.month - 1]}, {WEEKDAYS_UZ[d.weekday()]}"


def fmt_duration(minutes: int) -> str:
    h, m = divmod(int(minutes), 60)
    if h and m:
        return f"{h} soat {m} daqiqa"
    if h:
        return f"{h} soat"
    return f"{m} daqiqa"


def date_key(ts: int, tzname: str) -> str:
    return to_local(ts, tzname).strftime("%Y-%m-%d")


def relative_day_label(ts: int, tzname: str) -> str:
    today = local_now(tzname).date()
    d = to_local(ts, tzname).date()
    delta = (d - today).days
    if delta == 0:
        return "Bugun"
    if delta == 1:
        return "Ertaga"
    if delta == 2:
        return "Indinga"
    if delta == -1:
        return "Kecha"
    return fmt_date(ts, tzname)
