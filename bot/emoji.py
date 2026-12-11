"""Премиум-эмодзи. Если id не задан в emoji_ids.json — подставляется обычный эмодзи."""
import json
import pathlib

FALLBACK = {
    "coin": "💰", "ton": "💎", "star": "⭐", "list": "📋", "card": "💳",
    "shield": "🛡", "crown": "👑", "clock": "⏱", "check": "✅", "cross": "❌",
    "chart": "📈", "medal": "🏅", "user": "👤", "fire": "🔥", "trophy": "🏆",
    "photo": "📸", "hourglass": "⌛", "calc": "🧮", "bolt": "⚡",
}
_ids: dict[str, str] = {}
_p = pathlib.Path(__file__).resolve().parent.parent / "emoji_ids.json"
if _p.exists():
    _ids = json.loads(_p.read_text("utf-8"))


def e(name: str) -> str:
    ch = FALLBACK[name]
    cid = _ids.get(name)
    return f'<tg-emoji emoji-id="{cid}">{ch}</tg-emoji>' if cid else ch
