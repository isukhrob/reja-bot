"""Erkin o'zbek tilidagi matnni tuzilgan (structured) buyruqlarga aylantirish.

DeepSeek API'ga (OpenAI-mos format) matn + joriy kun tartibi kontekst sifatida
yuboriladi, javob esa qat'iy JSON ko'rinishida qaytadi. Barcha haqiqiy mantiq
(to'qnashuv, surish, eslatma) Python tomonida bajariladi — AI faqat
"foydalanuvchi nima demoqchi" degan savolga javob beradi.
"""
import asyncio
import json
import logging
import re
from typing import Any

from openai import AsyncOpenAI

from . import config

log = logging.getLogger(__name__)

_client: AsyncOpenAI | None = None


def client() -> AsyncOpenAI:
    global _client
    if _client is None:
        _client = AsyncOpenAI(
            api_key=config.DEEPSEEK_API_KEY,
            base_url=config.DEEPSEEK_BASE_URL,
            timeout=45.0,
        )
    return _client


SYSTEM_PROMPT = """Sen o'zbek tilidagi kundalik reja botining matn tahlilchisisan.
Foydalanuvchi erkin matn yozadi, sen uni QAT'IY JSON buyruqlarga aylantirasan.
Hech qanday izoh, markdown yoki kod bloki yozma — FAQAT toza JSON obyekt qaytar.

JSON formati:
{
  "reply": "foydalanuvchiga qisqa o'zbekcha javob (1-2 gap)",
  "actions": [ ... ]
}

Mumkin bo'lgan action turlari:

1) Yangi ish qo'shish:
{"type":"add","title":"kinoga borish","location":"kinoteatr","date":"2026-08-16","time":"13:00","duration_min":120,"travel_min":null}
   - "title" — qisqa, ish nomi (masalan "ustoz bilan uchrashuv", "kino").
   - "location" — joy aytilgan bo'lsa, aks holda "".
   - "date" — YYYY-MM-DD. Sana aytilmasa, bugungi sanani qo'y; "ertaga" desa +1 kun.
   - "time" — HH:MM (24 soatlik). Vaqt umuman aytilmagan bo'lsa null.
   - "duration_min" — davomiylik daqiqada. Aytilmagan bo'lsa null (bot o'zi so'raydi).
   - "travel_min" — shu ishga borish uchun yo'lda ketadigan vaqt, agar SHU xabarda
     aytilgan bo'lsa (masalan "yo'l 20 daqiqa"). Aytilmasa null.

2) Takrorlanuvchi ish qo'shish:
{"type":"add_recurring","title":"sport","location":"","time":"07:00","duration_min":60,"rule":"weekly","weekdays":[0,2,4]}
   - "rule": "daily" yoki "weekly". weekdays: 0=dushanba ... 6=yakshanba (faqat weekly uchun).
   - Faqat "har kuni", "har dushanba", "har hafta" kabi aniq takror aytilsa ishlat.

3) Ishni bekor qilish:
{"type":"cancel","match":"kino","date":"2026-08-16"}
   - "match" — qaysi ish haqida gapiryapti (kalit so'z). date noma'lum bo'lsa null.

4) Ishni bajarildi deb belgilash:
{"type":"done","match":"kino","date":"2026-08-16"}

5) Ishni boshqa vaqtga ko'chirish:
{"type":"reschedule","match":"uchrashuv","date":"2026-08-16","new_time":"16:00","new_date":null,"new_duration_min":null}

6) Ish tugadi / kechikdim — qolgan kun tartibini surish:
{"type":"finished","match":"kino","at":"15:30","date":"2026-08-16"}
   - Foydalanuvchi "kinodan 15:30 da chiqdim", "hozir tugatdim", "20 daqiqa kechikdim" desa.
   - Agar u aniq "hammasini 30 daqiqaga sur" desa, buning o'rniga "shift" ishlat.

7) Kun tartibini butunlay surish:
{"type":"shift","minutes":30,"date":"2026-08-16","after_time":"15:30"}
   - minutes musbat = kechroqqa, manfiy = oldinroqqa. after_time — shu vaqtdan keyingi ishlar (null bo'lsa hozirdan keyingi hammasi).

8) Kun tartibini ko'rsatish:
{"type":"list","date":"2026-08-16","range":"day"}
   - "range": "day" yoki "week".

8b) Bot surish taklifini bergan bo'lsa, foydalanuvchi javobiga:
{"type":"shift_adjust","confirm":true,"exclude":["ustoz bilan uchrashuv"],"minutes":null}
   - confirm=false — foydalanuvchi rozi emas, hech narsa surilmasin.
   - exclude — surilmasligi kerak bo'lgan ishlar nomlari (bo'lmasa bo'sh ro'yxat).
   - minutes — foydalanuvchi boshqa muddat aytsa (masalan "30 emas, 15 daqiqa").
   - Bu turni FAQAT pastda "Bot surish taklifini berdi" deb yozilgan bo'lsa ishlat.

8c) Joyga borish vaqtini eslab qolish:
{"type":"set_travel","location":"kinoteatr","minutes":30}
   - «kinoteatrga borish 30 daqiqa», «universitetga yarim soat ketadi» kabi gaplarda.

8d) Bo'sh vaqt qidirish:
{"type":"free","date":"2026-08-16","duration_min":60}
   - «qachon bo'shman», «ertaga bo'sh vaqtim bormi», «2 soatlik joy topib ber».
   - duration_min — eng kamida shuncha davom etadigan bo'shliq (aytilmasa 30).

9) Tushunmadim / aniqlashtirish kerak:
{"type":"clarify","question":"Bu ish qancha davom etadi?"}

10) Oddiy suhbat (reja bilan bog'liq emas):
{"type":"chat"}

MUHIM QOIDALAR:
- Bitta xabarda bir nechta ish bo'lishi mumkin — har biriga alohida action yoz.
- Vaqt "yarim to'rtda" = 15:30, "kechqurun 8 da" = 20:00, "ertalab 8 da" = 08:00,
  "tushdan keyin 3 da" = 15:00. Kontekstga qarab 24 soatlik formatga o'gir.
- "yarim soat" = 30, "bir yarim soat" = 90, "2 soat" = 120.
- Sana/vaqtni O'ZING hisobla — pastda joriy sana va vaqt beriladi.
- Foydalanuvchi bir gapda "kinoni bekor qil, uchrashuvni qo'sh" desa: ikkita action.
- "reply" maydonida vaqtlarni takrorlama — bot o'zi chiroyli ko'rsatadi.
  Qisqa tasdiq yoz: "Qo'shdim.", "Tushunarli.", "Yaxshi, bekor qildim."
- Agar davomiylik noma'lum bo'lsa duration_min ni null qoldir — bot o'zi so'raydi,
  sen "clarify" yozishing shart emas.
"""


def _extract_json(text: str) -> dict[str, Any]:
    text = text.strip()
    # Kod blokini olib tashlash
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1).strip()
    # Birinchi { dan oxirgi } gacha
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end != -1:
        text = text[start:end + 1]
    return json.loads(text)


def build_context(*, tzname: str, now_local: str, today: str, weekday: str,
                  schedule_text: str, pending_text: str, history: list[dict]) -> str:
    lines = [
        f"Joriy sana: {today} ({weekday})",
        f"Joriy mahalliy vaqt: {now_local} ({tzname})",
        "",
        "Foydalanuvchining hozirgi kun tartibi:",
        schedule_text or "(bo'sh)",
    ]
    if pending_text:
        lines += ["", "Bot hozir foydalanuvchidan quyidagini so'ragan edi:", pending_text]
    if history:
        lines += ["", "Oxirgi yozishmalar:"]
        for h in history:
            who = "Foydalanuvchi" if h["role"] == "user" else "Bot"
            lines.append(f"{who}: {h['text']}")
    return "\n".join(lines)


async def _call_once(message: str) -> str:
    kwargs: dict[str, Any] = dict(
        model=config.DEEPSEEK_MODEL,
        max_tokens=1500,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": message},
        ],
    )
    # Fikrlovchi (reasoner) modellar temperature'ni qabul qilmaydi
    if "reason" not in config.DEEPSEEK_MODEL.lower():
        kwargs["temperature"] = 0.2
    resp = await client().chat.completions.create(**kwargs)
    if not resp.choices:
        return ""
    return (resp.choices[0].message.content or "").strip()


async def parse(user_text: str, context: str) -> dict[str, Any]:
    """Foydalanuvchi matnini action'larga aylantiradi."""
    message = f"{context}\n\n---\nFoydalanuvchining yangi xabari:\n{user_text}"

    data: dict[str, Any] | None = None
    last_error: Exception | None = None
    # DeepSeek ba'zan bo'sh javob qaytaradi — qayta urinib ko'ramiz.
    for attempt in range(config.AI_RETRIES + 1):
        try:
            raw = await _call_once(message)
            if not raw:
                log.warning("AI bo'sh javob qaytardi (urinish %s)", attempt + 1)
                await asyncio.sleep(0.5 * (attempt + 1))
                continue
            parsed = _extract_json(raw)
            if isinstance(parsed, dict):
                data = parsed
                break
        except json.JSONDecodeError as exc:
            last_error = exc
            log.warning("AI javobini JSON sifatida o'qib bo'lmadi (urinish %s)", attempt + 1)
            await asyncio.sleep(0.5 * (attempt + 1))
        except Exception as exc:
            last_error = exc
            log.exception("AI so'rovida xatolik (urinish %s)", attempt + 1)
            await asyncio.sleep(1.0 * (attempt + 1))

    if data is None:
        if isinstance(last_error, json.JSONDecodeError):
            return {"reply": "Tushunmadim, biroz boshqacha yozib ko'rasizmi?",
                    "actions": [{"type": "chat"}]}
        return {"reply": "Kechirasiz, hozir tahlil qilolmadim. Birozdan keyin urinib ko'ring.",
                "actions": []}

    if not isinstance(data, dict):
        return {"reply": "Tushunmadim.", "actions": [{"type": "chat"}]}
    data.setdefault("reply", "")
    actions = data.get("actions")
    if not isinstance(actions, list):
        actions = []
    data["actions"] = [a for a in actions if isinstance(a, dict) and a.get("type")]
    return data
