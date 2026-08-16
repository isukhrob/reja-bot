"""Reja mantiqini AI'siz tekshirish (haqiqiy stsenariylar)."""
import os
import sys
import tempfile
from datetime import timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("BOT_TOKEN", "test")
os.environ.setdefault("DEEPSEEK_API_KEY", "test")
os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "test.db")

from app import db, planner as P, timeutil as T  # noqa: E402

TZ = "Asia/Tashkent"
UID = 999
TOMORROW = (T.local_now(TZ) + timedelta(days=1)).strftime("%Y-%m-%d")

passed, failed = 0, 0


def check(name, cond, extra=""):
    global passed, failed
    if cond:
        passed += 1
        print(f"  ✓ {name}")
    else:
        failed += 1
        print(f"  ✗ {name}  {extra}")


def plain(outcomes):
    return "\n".join(o.text for o in outcomes)


db.connect()
db.ensure_user(UID)

print("\n1) Kino qo'shish (13:00, 2 soat)")
out = P.do_add(UID, TZ, {"type": "add", "title": "kino", "location": "kinoteatr",
                         "date": TOMORROW, "time": "13:00", "duration_min": 120})
kino = db.q1("SELECT * FROM events WHERE tg_id=? AND title='kino'", (UID,))
check("hodisa yaratildi", kino is not None)
check("13:00 da boshlanadi", T.fmt_time(kino["start_ts"], TZ) == "13:00",
      T.fmt_time(kino["start_ts"], TZ))
check("13:00–15:00 oralig'i", T.fmt_range(kino["start_ts"], kino["duration_min"], TZ) == "13:00–15:00")
rems = db.q("SELECT * FROM reminders WHERE event_id=? ORDER BY offset_min DESC", (kino["id"],))
check("2 ta eslatma yaratildi", len(rems) == 2, str(len(rems)))
check("1-eslatma 12:00 da", T.fmt_time(rems[0]["fire_ts"], TZ) == "12:00",
      T.fmt_time(rems[0]["fire_ts"], TZ))
check("2-eslatma 12:50 da", T.fmt_time(rems[1]["fire_ts"], TZ) == "12:50",
      T.fmt_time(rems[1]["fire_ts"], TZ))

print("\n2) Davomiylik aytilmasa — bot so'raydi")
out = P.do_add(UID, TZ, {"type": "add", "title": "shifokor", "date": TOMORROW,
                         "time": "09:00", "duration_min": None})
check("savol berildi", "qancha davom etadi" in plain(out).lower(), plain(out))
check("tugmalar bor", out[0].markup is not None)
pend = db.get_pending(UID)
check("kutish saqlandi", pend and pend["kind"] == "ask_duration")
db.clear_pending(UID)

print("\n3) 14:00 da uchrashuv — to'qnashuv aniqlanishi kerak")
out = P.do_add(UID, TZ, {"type": "add", "title": "ustoz bilan uchrashuv",
                         "date": TOMORROW, "time": "14:00", "duration_min": 60})
txt = plain(out)
check("to'qnashuv haqida ogohlantirdi", "boshqa ishingiz bor" in txt, txt[:120])
check("kino ko'rsatildi", "kino" in txt)
check("13:00–15:00 ko'rsatildi", "13:00–15:00" in txt)
pend = db.get_pending(UID)
check("conflict kutishi saqlandi", pend and pend["kind"] == "conflict")

print("\n4) «Eskisidan keyin qo'y» — bo'sh vaqt topilishi kerak")
slot = P.next_free_slot(UID, T.parse_date_time(TOMORROW, "14:00", TZ), 60)
check("15:00 ga surildi", T.fmt_time(slot, TZ) == "15:00", T.fmt_time(slot, TZ))

print("\n5) «Kinoga borolmayman» — eskisini bekor qilib, yangisini qo'yish")
P.do_cancel(UID, TZ, {"type": "cancel", "match": "kinoga", "date": TOMORROW})
kino = db.get_event(kino["id"])
check("kino bekor qilindi", kino["status"] == "cancelled", kino["status"])
check("kino eslatmalari o'chdi",
      len(db.q("SELECT * FROM reminders WHERE event_id=?", (kino["id"],))) == 0)
out = P.do_add(UID, TZ, {"type": "add", "title": "ustoz bilan uchrashuv",
                         "date": TOMORROW, "time": "14:00", "duration_min": 60})
check("endi to'qnashuvsiz qo'shildi", "Qo'shdim" in plain(out), plain(out)[:120])
ustoz = db.q1("SELECT * FROM events WHERE tg_id=? AND title LIKE 'ustoz%' AND status='active'", (UID,))
check("14:00–15:00", T.fmt_range(ustoz["start_ts"], ustoz["duration_min"], TZ) == "14:00–15:00")

print("\n6) Kechikish stsenariysi: kino 13:00–15:00, 15:30 da chiqdim")
db.x("UPDATE events SET status='cancelled' WHERE id=?", (ustoz["id"],))
kino2 = P.create_event(UID, TZ, "kino", T.parse_date_time(TOMORROW, "13:00", TZ), 120)
sport = P.create_event(UID, TZ, "sport", T.parse_date_time(TOMORROW, "16:00", TZ), 60)
dars = P.create_event(UID, TZ, "ingliz tili darsi", T.parse_date_time(TOMORROW, "18:00", TZ), 90)
out = P.do_finished(UID, TZ, {"type": "finished", "match": "kino", "at": "15:30",
                              "date": TOMORROW})
txt = plain(out)
check("30 daqiqa kechikish aniqlandi", "30 daqiqa" in txt, txt[:200])
check("surish taklifi berildi", "suray" in txt)
check("sport taklifda bor", "sport" in txt)
check("16:00 → 16:30 ko'rsatildi", "16:30–17:30" in txt, txt)
check("dars ham taklifda", "18:30–20:00" in txt)
check("kino bajarildi deb belgilandi", db.get_event(kino2["id"])["status"] == "done")
check("kinoning haqiqiy davomiyligi 2.5 soat",
      db.get_event(kino2["id"])["duration_min"] == 150)

print("\n7) Tasdiqlash — vaqtlar haqiqatan ham suriladi")
pend = db.get_pending(UID)
res = P.apply_shift_plan(UID, TZ, pend["payload"]["items"])
db.clear_pending(UID)
sport = db.get_event(sport["id"])
dars = db.get_event(dars["id"])
check("sport 16:30 ga surildi", T.fmt_time(sport["start_ts"], TZ) == "16:30",
      T.fmt_time(sport["start_ts"], TZ))
check("dars 18:30 ga surildi", T.fmt_time(dars["start_ts"], TZ) == "18:30",
      T.fmt_time(dars["start_ts"], TZ))
r = db.q("SELECT * FROM reminders WHERE event_id=? ORDER BY offset_min DESC", (sport["id"],))
check("sport eslatmasi 15:30 ga ko'chdi", T.fmt_time(r[0]["fire_ts"], TZ) == "15:30",
      T.fmt_time(r[0]["fire_ts"], TZ))

print("\n8) Qisman rad etish — «darsni surma»")
sport2 = P.create_event(UID, TZ, "yugurish", T.parse_date_time(TOMORROW, "20:00", TZ), 30)
items = P.build_shift_plan(UID, TZ, 15, T.parse_date_time(TOMORROW, "17:00", TZ))
kept = [i for i in items if P._score("ingliz tili", i["title"]) < 0.55]
check("dars ro'yxatdan chiqarildi", all("ingliz" not in i["title"] for i in kept),
      str([i["title"] for i in kept]))
check("yugurish qoldi", any("yugurish" in i["title"] for i in kept))

print("\n9) Erta tugatish (manfiy surish)")
db.x("UPDATE events SET status='cancelled' WHERE tg_id=?", (UID,))
a = P.create_event(UID, TZ, "yig'ilish", T.parse_date_time(TOMORROW, "10:00", TZ), 120)
b = P.create_event(UID, TZ, "tushlik", T.parse_date_time(TOMORROW, "13:00", TZ), 60)
out = P.do_finished(UID, TZ, {"type": "finished", "match": "yig'ilish", "at": "11:30",
                              "date": TOMORROW})
txt = plain(out)
check("erta tugagani aniqlandi", "oldinroqqa" in txt, txt[:200])
check("tushlik 12:30 ga taklif qilindi", "12:30–13:30" in txt, txt)

print("\n10) Takroriy ish")
db.x("UPDATE events SET status='cancelled' WHERE tg_id=?", (UID,))
today_wd = T.local_now(TZ).weekday()
out = P.do_add_recurring(UID, TZ, {"type": "add_recurring", "title": "sport",
                                   "time": "23:50", "duration_min": 60,
                                   "rule": "weekly", "weekdays": [today_wd, (today_wd + 1) % 7]})
check("takroriy qo'shildi", "Takroriy ish qo'shildi" in plain(out))
recs = db.active_recurrences(UID)
check("bazada bor", len(recs) == 1)
created = db.q("SELECT * FROM events WHERE recurrence_id=?", (recs[0]["id"],))
check("hodisalar yaratildi", len(created) >= 1, f"{len(created)} ta")
before = len(created)
P.materialize_recurrences(UID, TZ)
after = len(db.q("SELECT * FROM events WHERE recurrence_id=?", (recs[0]["id"],)))
check("takrorlanib ikki marta yaratilmadi", before == after, f"{before} -> {after}")

print("\n11) Ertalabki xulosa matni")
db.x("UPDATE events SET status='cancelled' WHERE tg_id=?", (UID,))
lo, _ = T.day_bounds(TZ, 0)
P.create_event(UID, TZ, "ertalabki mashq", lo + 8 * 3600, 45)
P.create_event(UID, TZ, "uchrashuv", lo + 15 * 3600, 60)
mt = P.morning_text(UID, TZ)
check("xulosada 2 ta ish bor", "ertalabki mashq" in mt and "uchrashuv" in mt)
check("jami vaqt ko'rsatildi", "1 soat 45 daqiqa" in mt, mt)

print("\n12) Davomiylikni matndan o'qish")
from app.handlers import _parse_duration  # noqa: E402
cases = {"2 soat": 120, "30 daqiqa": 30, "1 soat 30 daqiqa": 90, "yarim soat": 30,
         "90": 90, "1.5 soat": 90, "45 daq": 45, "salom": None}
for text, want in cases.items():
    got = _parse_duration(text)
    check(f"«{text}» → {want}", got == want, f"olindi: {got}")

print("\n13) Yo'l vaqti: «kinoteatrga borish 30 daqiqa»")
db.x("UPDATE events SET status='cancelled' WHERE tg_id=?", (UID,))
out = P.do_set_travel(UID, TZ, {"type": "set_travel", "location": "kinoteatr",
                                "minutes": 30})
check("joy eslab qolindi", "kinoteatr" in plain(out) and "30 daqiqa" in plain(out))
check("bazada saqlandi", len(db.all_places(UID)) == 1)
out = P.do_add(UID, TZ, {"type": "add", "title": "kino", "location": "kinoteatr",
                         "date": TOMORROW, "time": "13:00", "duration_min": 120})
kino3 = db.q1("SELECT * FROM events WHERE tg_id=? AND status='active' AND title='kino'", (UID,))
check("yo'l vaqti avtomatik qo'llandi", kino3["travel_min"] == 30, str(kino3["travel_min"]))
check("chiqish vaqti 12:30 deb ko'rsatildi", "12:30</b> da chiqing" in plain(out), plain(out))
rems = db.q("SELECT * FROM reminders WHERE event_id=? ORDER BY kind", (kino3["id"],))
check("3 ta eslatma (2 oldin + 1 chiqish)", len(rems) == 3, str(len(rems)))
dep = [r for r in rems if r["kind"] == "departure"]
check("chiqish eslatmasi 12:30 da", dep and T.fmt_time(dep[0]["fire_ts"], TZ) == "12:30",
      T.fmt_time(dep[0]["fire_ts"], TZ) if dep else "yo'q")

print("\n14) «Ulgurmaysiz» ogohlantirishi")
P.create_event(UID, TZ, "yig'ilish", T.parse_date_time(TOMORROW, "11:30", TZ), 80)
kino3 = db.get_event(kino3["id"])
warns = P.travel_warnings(UID, kino3, TZ)
check("ogohlantirish berildi", len(warns) == 1, str(warns))
check("yetishmaydigan vaqt hisoblandi", warns and "20 daqiqa yetishmaydi" in warns[0],
      str(warns))

print("\n15) Bo'sh vaqt qidirish")
db.x("UPDATE events SET status='cancelled' WHERE tg_id=?", (UID,))
P.create_event(UID, TZ, "yig'ilish", T.parse_date_time(TOMORROW, "10:00", TZ), 120)
P.create_event(UID, TZ, "kino", T.parse_date_time(TOMORROW, "16:00", TZ), 120, "kinoteatr")
out = P.do_free(UID, TZ, {"type": "free", "date": TOMORROW, "duration_min": 60})
txt = plain(out)
check("08:00–10:00 bo'sh", "08:00–10:00" in txt, txt)
check("12:00–15:30 bo'sh (yo'l vaqti hisobga olindi)", "12:00–15:30" in txt, txt)
check("18:00–22:00 bo'sh", "18:00–22:00" in txt, txt)
check("18:00–22:00 aynan 4 soat — 4 soatlik so'rovda chiqadi",
      "18:00–22:00" in plain(P.do_free(UID, TZ, {"date": TOMORROW, "duration_min": 240})))
out = P.do_free(UID, TZ, {"type": "free", "date": TOMORROW, "duration_min": 300})
check("5 soatlik bo'sh vaqt yo'q", "bo'sh vaqt yo'q" in plain(out), plain(out))

print("\n16) Kechqurungi tekshiruv")
db.x("UPDATE events SET status='cancelled' WHERE tg_id=?", (UID,))
lo, _ = T.day_bounds(TZ, 0)
now = T.now_ts()
if now - lo > 3 * 3600:
    past1 = P.create_event(UID, TZ, "o'tgan ish", now - 2 * 3600, 60)
    P.create_event(UID, TZ, "kelajakdagi ish", now + 3 * 3600, 60)
    res = P.evening_check(UID, TZ)
    check("tekshiruv ishga tushdi", res is not None)
    if res:
        text, evs = res
        check("faqat tugagan ish so'raldi", len(evs) == 1 and evs[0]["title"] == "o'tgan ish",
              str([e["title"] for e in evs]))
        check("matnda savol bor", "bajardingizmi" in text)
    db.update_event(past1["id"], status="done")
    res2 = P.evening_check(UID, TZ)
    check("belgilangandan keyin so'ramaydi", res2 is None)
else:
    print("  (o'tkazib yuborildi — hozir kun juda erta)")

print("\n17) Baza migratsiyasi (eski bazaga yangi ustunlar)")
import sqlite3 as _s
tmp = os.path.join(tempfile.mkdtemp(), "old.db")
c = _s.connect(tmp)
c.executescript("""
CREATE TABLE users(tg_id INTEGER PRIMARY KEY, tz TEXT NOT NULL, morning_hour INTEGER,
  morning_minute INTEGER, last_morning TEXT, last_materialized TEXT, created_at INTEGER);
CREATE TABLE events(id INTEGER PRIMARY KEY, tg_id INTEGER, title TEXT, location TEXT,
  start_ts INTEGER, duration_min INTEGER, status TEXT, origin TEXT, recurrence_id INTEGER,
  note TEXT, created_at INTEGER);
CREATE TABLE reminders(id INTEGER PRIMARY KEY, event_id INTEGER, tg_id INTEGER,
  offset_min INTEGER, fire_ts INTEGER, sent INTEGER);
""")
c.execute("INSERT INTO users VALUES(1,'Asia/Tashkent',7,0,'','',0)")
c.commit()
c.executescript(db.SCHEMA)
db._migrate(c)
c.commit()
cols = {r[1] for r in c.execute("PRAGMA table_info(events)")}
check("events.travel_min qo'shildi", "travel_min" in cols)
cols = {r[1] for r in c.execute("PRAGMA table_info(users)")}
check("users.last_evening qo'shildi", "last_evening" in cols)
cols = {r[1] for r in c.execute("PRAGMA table_info(reminders)")}
check("reminders.kind qo'shildi", "kind" in cols)
check("eski ma'lumot saqlandi",
      c.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1)
c.close()

print("\n18) DeepSeek AI qatlami (soxta javob bilan)")
import asyncio  # noqa: E402
from app import ai  # noqa: E402


class _Msg:
    def __init__(self, content): self.content = content


class _Choice:
    def __init__(self, content): self.message = _Msg(content)


class _Resp:
    def __init__(self, content): self.choices = [_Choice(content)]


class _FakeCompletions:
    def __init__(self, replies): self.replies, self.calls = list(replies), 0

    async def create(self, **kwargs):
        self.kwargs = kwargs
        r = self.replies[min(self.calls, len(self.replies) - 1)]
        self.calls += 1
        if isinstance(r, Exception):
            raise r
        return _Resp(r)


class _FakeClient:
    def __init__(self, replies):
        self.chat = type("C", (), {"completions": _FakeCompletions(replies)})()


def use(replies):
    fc = _FakeClient(replies)
    ai.client = lambda: fc
    return fc

ai.config.AI_RETRIES = 2

fc = use(['{"reply":"Qo\'shdim.","actions":[{"type":"add","title":"kino","time":"13:00","duration_min":120}]}'])
res = asyncio.run(ai.parse("13:00 da kinoga, 2 soat", "kontekst"))
check("JSON javob o'qildi", res["actions"][0]["title"] == "kino", str(res))
check("reply olindi", res["reply"] == "Qo'shdim.")
check("JSON rejimi yoqilgan",
      fc.chat.completions.kwargs["response_format"] == {"type": "json_object"})
check("model uzatildi", "deepseek" in fc.chat.completions.kwargs["model"])
check("system prompt yuborildi",
      fc.chat.completions.kwargs["messages"][0]["role"] == "system")
check("promptda 'JSON' so'zi bor (json_mode talabi)",
      "JSON" in ai.SYSTEM_PROMPT.upper())

fc = use(["", "", '{"reply":"ok","actions":[]}'])
res = asyncio.run(ai.parse("salom", "kontekst"))
check("bo'sh javobdan keyin qayta urindi", fc.chat.completions.calls == 3,
      f"{fc.chat.completions.calls} marta")
check("uchinchi urinishda muvaffaqiyat", res["reply"] == "ok", str(res))

fc = use(["bu JSON emas"])
res = asyncio.run(ai.parse("salom", "kontekst"))
check("buzuq JSON'da yiqilmadi", "actions" in res and isinstance(res["actions"], list))

fc = use([RuntimeError("tarmoq xatosi")])
res = asyncio.run(ai.parse("salom", "kontekst"))
check("tarmoq xatosida chiroyli xabar", "urinib ko'ring" in res["reply"], str(res))

fc = use(['```json\n{"reply":"a","actions":[{"type":"list"}]}\n```'])
res = asyncio.run(ai.parse("bugun nima bor", "kontekst"))
check("kod bloki ichidagi JSON o'qildi", res["actions"][0]["type"] == "list")

fc = use(['{"reply":"a","actions":[{"noType":1},"matn",{"type":"add"}]}'])
res = asyncio.run(ai.parse("x", "y"))
check("noto'g'ri action'lar filtrlandi", len(res["actions"]) == 1, str(res["actions"]))

print(f"\n{'='*44}\nNatija: {passed} ta o'tdi, {failed} ta xato\n{'='*44}")
sys.exit(1 if failed else 0)
