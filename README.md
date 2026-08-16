# 📅 Reja Bot — kundalik reja va eslatma boti

Telegram botga oddiy o'zbek tilida yozasiz, u vaqtni o'zi tushunadi, kun tartibingizni
yuritadi va har bir ishdan **1 soat** va **10 daqiqa** oldin eslatadi.

---

## Nima qila oladi

| Siz yozasiz | Bot nima qiladi |
|---|---|
| «soat 13:00 da do'stim bilan kinoga, 2 soat» | 13:00–15:00 ga qo'shadi, 12:00 va 12:50 da eslatadi |
| «14:00 da ustozim bilan uchrashuv» | ⚠️ «13:00–15:00 da kinodasiz» deb ogohlantiradi va variant so'raydi |
| «kinoga borolmayman» | Kinoni bekor qiladi, uchrashuvni qo'shadi |
| «kinodan 15:30 da chiqdim» | Qolgan barcha ishlarni 30 daqiqa keyinroqqa surishni taklif qiladi |
| «uchrashuvni surma, u o'z vaqtida» | Faqat qolganlarini suradi |
| «ertaga 10 da shifokorga» | Davomiyligini so'raydi (tugmalar bilan) |
| «har dushanba va payshanba 07:00 da sport, 1 soat» | 🔁 takroriy ish qo'shadi |
| «kinoteatrga borish 30 daqiqa» | 🚶 joyni eslab qoladi, **12:30 da chiqing** deb eslatadi |
| «ertaga qachon bo'shman?» | 🟢 kun ichidagi bo'sh oraliqlarni ko'rsatadi |
| Har kuni **07:00** da | ☀️ butun kun tartibini bitta xabarda yuboradi |
| Har kuni **22:00** da | 🌙 belgilanmagan ishlarni so'raydi |

Har eslatma ostida tugmalar: **✅ Bajardim · 🗑 Bekor qildim · ⏱ +30 daq**

### 🚶 Yo'l vaqti qanday ishlaydi

Bir marta «kinoteatrga borish 30 daqiqa» deb yozsangiz, bot buni **doimiy eslab qoladi**.
Keyin o'sha joyga bog'liq har bir ishga:

- qo'shimcha **«Chiqish vaqti!»** eslatmasi keladi (13:00 lik kino uchun — 12:30 da)
- oldingi ish bilan orasida vaqt yetmasa ogohlantiradi:
  *«yig'ilish 12:50 da tugaydi, kinoga yo'l 30 daqiqa — 20 daqiqa yetishmaydi»*
- bo'sh vaqt qidirishda yo'l vaqti ham band deb hisoblanadi

Saqlangan joylarni `/joylar` orqali ko'rish va o'chirish mumkin.

### Komandalar
```
/bugun     — bugungi kun tartibi
/ertaga    — ertangi kun
/hafta     — yaqin 7 kun
/bosh      — bugungi bo'sh vaqtlar
/joylar    — joylar va yo'l vaqti (o'chirish ham shu yerda)
/takroriy  — takrorlanuvchi ishlar (o'chirish ham shu yerda)
/vaqt      — vaqt mintaqasi va ertalabki xulosa soatini o'zgartirish
/yordam    — yordam
```

---

## 1-qadam: Telegram bot yaratish

1. Telegramda [@BotFather](https://t.me/BotFather) ga kiring
2. `/newbot` → bot nomini va username'ini yozing
3. U sizga **token** beradi: `123456789:AAE...` — shuni saqlab qo'ying

## 2-qadam: DeepSeek API kaliti

1. [platform.deepseek.com](https://platform.deepseek.com) da ro'yxatdan o'ting
2. **API Keys → Create new API key** → kalitni nusxa oling (`sk-...`)
   ⚠️ Kalit faqat bir marta ko'rsatiladi — darhol saqlab qo'ying
3. **Top up** bo'limida $2 lik kredit qo'shing — bir necha oyga yetadi

**Narxi** (1 million token uchun):

| Model | Kirish (yangi) | Kirish (kesh) | Chiqish |
|---|---|---|---|
| `deepseek-v4-pro` (standart) | $0.435 | $0.003625 | $0.87 |
| `deepseek-v4-flash` (arzon) | $0.14 | $0.0028 | $0.28 |

Bitta xabar ~2000 token kirish + ~200 token chiqish. Kuniga 30 xabar yozsangiz,
**oyiga taxminan $0.30–0.60** chiqadi. DeepSeek tizim promptini keshlaydi, shuning
uchun amalda bundan ham arzon bo'ladi.

Tejash uchun `DEEPSEEK_MODEL=deepseek-v4-flash` qilib qo'ying — oddiy gaplarni u ham
yaxshi tushunadi. Murakkab jumlalarda («kinodan chiqdim, hammasini sur, lekin
uchrashuvni tegma») `pro` aniqroq ishlaydi.

## 3-qadam: O'z Telegram ID'ingizni bilib olish (ixtiyoriy, lekin tavsiya)

[@userinfobot](https://t.me/userinfobot) ga `/start` yozing — u sizga raqamli ID beradi.
Uni `ALLOWED_USER_IDS` ga yozsangiz, botdan faqat siz foydalana olasiz.

---

## 4-qadam: Deploy

### A variant — Railway (eng oson)

1. Bu papkani GitHub'ga yuklang (yangi **private** repo yarating)
2. [railway.app](https://railway.app) → **New Project → Deploy from GitHub repo**
3. Repo'ni tanlang. Railway `Dockerfile` ni o'zi topadi.
4. **Variables** bo'limiga qo'shing:
   ```
   BOT_TOKEN=123456789:AAE...
   DEEPSEEK_API_KEY=sk-...
   ALLOWED_USER_IDS=<sizning ID>
   DEFAULT_TZ=Asia/Tashkent
   DB_PATH=/data/reja.db
   ```
5. ⚠️ **Muhim:** **Settings → Volumes → New Volume**, mount path: `/data`
   (busiz har deploy'da rejalaringiz o'chib ketadi)
6. Deploy tugagach, botga Telegramda `/start` yozing

### B variant — Fly.io (doimiy bepul limit kattaroq)

```bash
fly launch --no-deploy          # app nomini kiriting
fly volumes create reja_data --size 1
fly secrets set BOT_TOKEN="..." DEEPSEEK_API_KEY="..." ALLOWED_USER_IDS="..."
fly deploy
```

### C variant — o'z kompyuteringizda sinash

```bash
pip install -r requirements.txt
cp .env.example .env      # va ichini to'ldiring
python main.py
```

---

## Sozlamalar (environment variables)

| O'zgaruvchi | Standart | Izoh |
|---|---|---|
| `BOT_TOKEN` | — | **majburiy**, BotFather'dan |
| `DEEPSEEK_API_KEY` | — | **majburiy** |
| `ALLOWED_USER_IDS` | bo'sh | vergul bilan; bo'sh = hamma foydalanadi |
| `DEFAULT_TZ` | `Asia/Tashkent` | vaqt mintaqasi |
| `DB_PATH` | `reja.db` | baza fayli (Railway/Fly'da `/data/reja.db`) |
| `MORNING_HOUR` / `MORNING_MINUTE` | `7` / `0` | ertalabki xulosa vaqti |
| `EVENING_HOUR` / `EVENING_MINUTE` | `22` / `0` | kechqurungi tekshiruv vaqti |
| `EVENING_ENABLED` | `1` | `0` qilsangiz kechqurun so'ramaydi |
| `DAY_START_HOUR` / `DAY_END_HOUR` | `8` / `22` | bo'sh vaqt qidirish oralig'i |
| `DEEPSEEK_MODEL` | `deepseek-v4-pro` | arzonroq: `deepseek-v4-flash` |
| `DEEPSEEK_BASE_URL` | `https://api.deepseek.com` | odatda o'zgartirilmaydi |
| `AI_RETRIES` | `2` | API bo'sh javob bersa qayta urinish soni |
| `TICK_SECONDS` | `20` | eslatmalarni tekshirish oralig'i |

---

## Loyiha tuzilishi

```
main.py              — ishga tushirish
app/config.py        — sozlamalar
app/db.py            — SQLite baza (users, events, reminders, recurrences, places)
app/timeutil.py      — vaqt mintaqasi, formatlash
app/ai.py            — matn → buyruq (DeepSeek API, JSON rejimi)
app/planner.py       — reja mantiqi: to'qnashuv, surish, yo'l vaqti, bo'sh vaqt
app/handlers.py      — Telegram xabarlari va tugmalar
app/scheduler.py     — eslatmalar, ertalabki xulosa, kechqurungi tekshiruv
tests/test_logic.py  — 67 ta test (AI'siz ishlaydi)
```

Testlarni ishga tushirish:
```bash
python tests/test_logic.py
```

---

## Muhim texnik jihatlar

- **AI faqat matnni tushunadi**, qaror qabul qilmaydi. To'qnashuv, surish, eslatma —
  hammasi Python'da deterministik hisoblanadi, shuning uchun bot vaqt bilan xato qilmaydi.
- **Vaqtlar bazada UTC** saqlanadi, ekranga sizning mintaqangizda chiqadi —
  soat o'zgarishlari muammo tug'dirmaydi.
- **Bot o'chib qolsa** ham hech narsa yo'qolmaydi: eslatmalar bazada, qayta ishga
  tushganda davom etadi. Faqat o'chib turgan paytdagi eslatmalar keyin yuborilmaydi
  (30 daqiqadan eskisi tashlab yuboriladi).
- **DeepSeek JSON rejimida** (`response_format={"type":"json_object"}`) ishlaydi, ya'ni
  javob har doim to'g'ri JSON bo'ladi. API ba'zan bo'sh javob qaytarishi mumkin —
  bunday holda bot avtomatik 2 marta qayta uradi (`AI_RETRIES`).
- **Boshqa provayderga o'tish oson:** `DEEPSEEK_BASE_URL` va `DEEPSEEK_MODEL` ni
  o'zgartirsangiz bo'ldi — kod OpenAI-mos formatda yozilgan (OpenAI, Together,
  OpenRouter, Groq va boshqalar ishlaydi).
