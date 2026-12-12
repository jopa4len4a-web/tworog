import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()
CURRENCY = "USDT"         # валюта оборота (закрытие ордеров)
RUB = "₽"                 # «хав» (сумма, под которую нужен ордер) указывается в рублях
FRAME_DAYS = 3            # сколько активных дней нужно для рамки на аватарке


def _ints(v: str) -> list[int]:
    return [int(x) for x in v.replace(" ", "").split(",") if x.lstrip("-").isdigit()]


@dataclass(frozen=True)
class Config:
    token: str
    chat_ids: list[int]
    admin_ids: list[int]
    proof_chat_id: int | None
    offer_ttl_min: int
    tz: str
    db_path: str


cfg = Config(
    token=os.getenv("BOT_TOKEN", ""),
    chat_ids=[c for c in _ints(os.getenv("CHAT_IDS") or os.getenv("CHAT_ID") or "") if c != 0],
    admin_ids=_ints(os.getenv("ADMIN_IDS", "")),
    proof_chat_id=int(os.getenv("PROOF_CHAT_ID")) if os.getenv("PROOF_CHAT_ID") else None,
    offer_ttl_min=int(os.getenv("OFFER_TTL_MIN", "60")),
    tz=os.getenv("TZ", "Europe/Moscow"),
    db_path=os.getenv("DB_PATH", "data/bot.db"),
)
