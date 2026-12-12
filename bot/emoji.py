"""Премиум-эмодзи. Ids берутся из emoji_ids.json (его заполняет /genemoji). Нет id — обычный эмодзи."""
import json
import pathlib

FALLBACK = {
    "coin": "💰", "ton": "💎", "star": "⭐", "list": "📋", "card": "💳",
    "shield": "🛡", "crown": "👑", "clock": "⏱", "check": "✅", "cross": "❌",
    "chart": "📈", "medal": "🏅", "user": "👤", "fire": "🔥", "trophy": "🏆",
    "photo": "📸", "hourglass": "⌛", "calc": "🧮", "bolt": "⚡",
}
PATH = pathlib.Path(__file__).resolve().parent.parent / "emoji_ids.json"
_ids: dict[str, str] = {}


def load() -> dict[str, str]:
    global _ids
    _ids = json.loads(PATH.read_text("utf-8")) if PATH.exists() else {}
    return _ids


def save(ids: dict[str, str]):
    PATH.write_text(json.dumps(ids, ensure_ascii=False, indent=2), "utf-8")
    load()


def e(name: str) -> str:
    ch = FALLBACK[name]
    cid = _ids.get(name)
    return f'<tg-emoji emoji-id="{cid}">{ch}</tg-emoji>' if cid else ch


load()
