"""Bot konfiguratsiyasi — barcha sozlamalar environment variable orqali."""
import os
from dotenv import load_dotenv

load_dotenv()


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


# --- Majburiy ---
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "").strip()

# --- Ixtiyoriy ---
# Faqat shu ID'lardagi foydalanuvchilar botdan foydalana oladi (vergul bilan).
# Bo'sh bo'lsa — hamma foydalana oladi.
_allowed = os.getenv("ALLOWED_USER_IDS", "").strip()
ALLOWED_USER_IDS = {int(x) for x in _allowed.replace(" ", "").split(",") if x} if _allowed else set()

# DeepSeek API (OpenAI-mos format)
DEEPSEEK_BASE_URL = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com").strip()
# Model: deepseek-v4-pro (aniqroq) yoki deepseek-v4-flash (3 barobar arzon)
DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-v4-pro").strip()
# API javob bermasa necha marta qayta urinish
AI_RETRIES = _int("AI_RETRIES", 2)

# Vaqt mintaqasi (IANA nomi)
DEFAULT_TZ = os.getenv("DEFAULT_TZ", "Asia/Tashkent").strip()

# Baza fayli. Railway/Fly'da volume ulasangiz: /data/reja.db
DB_PATH = os.getenv("DB_PATH", os.path.join(os.getcwd(), "reja.db"))

# Ertalabki xulosa vaqti (mahalliy vaqt bilan)
MORNING_HOUR = _int("MORNING_HOUR", 7)
MORNING_MINUTE = _int("MORNING_MINUTE", 0)

# Kechqurungi tekshiruv: bajarilmagan ishlarni so'rash vaqti
EVENING_HOUR = _int("EVENING_HOUR", 22)
EVENING_MINUTE = _int("EVENING_MINUTE", 0)
EVENING_ENABLED = os.getenv("EVENING_ENABLED", "1").strip() not in ("0", "false", "no")

# Bo'sh vaqt qidirishda hisobga olinadigan kun oralig'i (mahalliy soat)
DAY_START_HOUR = _int("DAY_START_HOUR", 8)
DAY_END_HOUR = _int("DAY_END_HOUR", 22)

# Eslatma nuqtalari — hodisa boshlanishidan necha daqiqa oldin (daqiqada)
REMINDER_OFFSETS = [60, 10]

# Scheduler necha soniyada bir tekshiradi
TICK_SECONDS = _int("TICK_SECONDS", 20)

# Standart davomiylik (agar foydalanuvchi "bilmadim" desa)
DEFAULT_DURATION_MIN = _int("DEFAULT_DURATION_MIN", 60)


def validate() -> None:
    missing = []
    if not BOT_TOKEN:
        missing.append("BOT_TOKEN")
    if not DEEPSEEK_API_KEY:
        missing.append("DEEPSEEK_API_KEY")
    if missing:
        raise SystemExit(
            "Quyidagi environment variable'lar yo'q: " + ", ".join(missing) +
            "\n.env faylini yoki hosting sozlamalarini tekshiring."
        )
