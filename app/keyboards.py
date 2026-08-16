"""Inline tugmalar."""
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup


def _kb(rows: list[list[InlineKeyboardButton]]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=rows)


def duration_kb() -> InlineKeyboardMarkup:
    return _kb([
        [
            InlineKeyboardButton(text="30 daq", callback_data="dur:30"),
            InlineKeyboardButton(text="1 soat", callback_data="dur:60"),
            InlineKeyboardButton(text="1.5 soat", callback_data="dur:90"),
        ],
        [
            InlineKeyboardButton(text="2 soat", callback_data="dur:120"),
            InlineKeyboardButton(text="3 soat", callback_data="dur:180"),
            InlineKeyboardButton(text="4 soat", callback_data="dur:240"),
        ],
        [InlineKeyboardButton(text="✖️ Bekor qilish", callback_data="dur:cancel")],
    ])


def conflict_kb(can_place_after: bool = True) -> InlineKeyboardMarkup:
    rows = []
    if can_place_after:
        rows.append([InlineKeyboardButton(
            text="⏩ Yangisini eskisidan keyin qo'y", callback_data="conf:after")])
    rows += [
        [InlineKeyboardButton(text="🗑 Eskisini bekor qil, yangisini qo'y",
                              callback_data="conf:cancel_old")],
        [InlineKeyboardButton(text="🤝 Ikkalasini ham qoldir", callback_data="conf:keep_both")],
        [InlineKeyboardButton(text="✖️ Yangisini qo'shma", callback_data="conf:skip")],
    ]
    return _kb(rows)


def shift_kb() -> InlineKeyboardMarkup:
    return _kb([
        [InlineKeyboardButton(text="✅ Tasdiqlayman", callback_data="shift:yes")],
        [InlineKeyboardButton(text="✖️ Kerak emas", callback_data="shift:no")],
    ])


def event_kb(event_id: int) -> InlineKeyboardMarkup:
    return _kb([
        [
            InlineKeyboardButton(text="✅ Bajardim", callback_data=f"ev:done:{event_id}"),
            InlineKeyboardButton(text="🗑 Bekor", callback_data=f"ev:cancel:{event_id}"),
        ],
        [
            InlineKeyboardButton(text="⏱ +15 daq", callback_data=f"ev:snooze:{event_id}:15"),
            InlineKeyboardButton(text="⏱ +30 daq", callback_data=f"ev:snooze:{event_id}:30"),
            InlineKeyboardButton(text="⏱ +1 soat", callback_data=f"ev:snooze:{event_id}:60"),
        ],
    ])


def evening_kb(events) -> InlineKeyboardMarkup:
    rows = []
    for e in events[:8]:
        title = e["title"]
        short = title if len(title) <= 16 else title[:15] + "…"
        rows.append([
            InlineKeyboardButton(text=f"✅ {short}", callback_data=f"ev:done:{e['id']}"),
            InlineKeyboardButton(text="➡️ ertaga", callback_data=f"ev:tomorrow:{e['id']}"),
            InlineKeyboardButton(text="🗑", callback_data=f"ev:cancel:{e['id']}"),
        ])
    rows.append([InlineKeyboardButton(text="✅ Hammasini bajardim",
                                      callback_data="eve:alldone")])
    return _kb(rows)


def reminder_kb(event_id: int) -> InlineKeyboardMarkup:
    return _kb([
        [
            InlineKeyboardButton(text="👌 Bildim", callback_data=f"ev:ack:{event_id}"),
            InlineKeyboardButton(text="✅ Bajardim", callback_data=f"ev:done:{event_id}"),
        ],
        [
            InlineKeyboardButton(text="🗑 Bekor qildim", callback_data=f"ev:cancel:{event_id}"),
            InlineKeyboardButton(text="⏱ +30 daq", callback_data=f"ev:snooze:{event_id}:30"),
        ],
    ])
