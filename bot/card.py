"""Profile card authored as SVG; rasterized only for Telegram photo transport."""
import base64
import io
from html import escape
import math

from PIL import Image

from .config import CURRENCY, FRAME_DAYS
from .utils import fmt

W, H = 1200, 660


def _avatar_data(raw: bytes | None) -> str | None:
    if not raw:
        return None
    try:
        im = Image.open(io.BytesIO(raw)).convert("RGB")
        out = io.BytesIO()
        im.save(out, format="PNG", optimize=True)
        return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode("ascii")
    except Exception:
        return None


def _fit_name(name: str, max_chars: int = 24) -> str:
    name = name.strip() or "Участник"
    return name if len(name) <= max_chars else name[:max_chars - 1] + "…"


def make_card(*, user_id: int, name: str, username: str | None, rank: str, orders: int, turnover: float,
              best: float, days: int, avatar: bytes | None, next_name: str | None = None,
              progress: float = 0.0) -> bytes:
    framed = days >= FRAME_DAYS
    avatar_uri = _avatar_data(avatar)
    initials = escape((name.strip() or "?")[0].upper())
    safe_name = escape(_fit_name(name))
    safe_user = escape("@" + username) if username else ""
    safe_rank = escape(rank)
    safe_next = escape(next_name or "Максимальный статус")
    progress = max(0.0, min(1.0, float(progress))) if next_name else 1.0
    pct = round(progress * 100)
    wave_paths = []
    phase = (user_id % 628) / 100.0
    for i in range(17):
        points = []
        t = i / 16
        for x in range(430, 1201, 16):
            y = 330 + (t - .5) * 250 * (.55 + .45 * math.sin(x / 340 + phase))
            y += 35 * math.sin(x / 190 + phase + t * 2.2)
            y += 15 * math.sin(x / 85 - phase + t * 4)
            points.append(f"{x},{y:.1f}")
        wave_paths.append(
            f'<polyline points="{" ".join(points)}" fill="none" stroke="#cbd1dc" '
            f'stroke-opacity="{0.10 + 0.24 * (1 - abs(t-.5)*2):.3f}" stroke-width="1.5"/>'
        )
    avatar = (f'<image href="{avatar_uri}" x="88" y="185" width="290" height="290" '
              f'preserveAspectRatio="xMidYMid slice" clip-path="url(#avatarClip)"/>'
              if avatar_uri else
              f'<text x="233" y="365" text-anchor="middle" font-size="150" font-weight="700" '
              f'fill="#dce1e9">{initials}</text>')
    ring = ('<circle cx="233" cy="330" r="157" fill="none" stroke="url(#silver)" stroke-width="12"/>'
            '<circle cx="233" cy="330" r="166" fill="none" stroke="#ffffff" stroke-opacity=".13" stroke-width="2"/>'
            if framed else
            '<circle cx="233" cy="330" r="151" fill="none" stroke="#626a78" stroke-width="3"/>')
    badge = ('<g transform="translate(348 445)"><circle r="29" fill="#e5e9ef" stroke="#202329" stroke-width="5"/>'
             '<path d="M-13 1 L-3 11 L15 -12" fill="none" stroke="#252930" stroke-width="7" '
             'stroke-linecap="round" stroke-linejoin="round"/></g>' if framed else "")
    stats = [
        ("ОРДЕРОВ", str(orders)),
        (f"ОБОРОТ · {CURRENCY}", fmt(turnover)),
        ("ЛУЧШИЙ ОРДЕР", fmt(best)),
    ]
    stat_svg = []
    for i, (label, value) in enumerate(stats):
        x = 500 + i * 218
        if i:
            stat_svg.append(f'<path d="M{x-24} 390 V474" stroke="#ffffff" stroke-opacity=".14"/>')
        stat_svg.append(
            f'<text x="{x}" y="432" class="value">{escape(value)}</text>'
            f'<text x="{x}" y="469" class="label">{escape(label)}</text>'
        )
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink"
      width="{W}" height="{H}" viewBox="0 0 {W} {H}">
      <defs>
        <linearGradient id="bg" x2="1" y2="1"><stop stop-color="#101216"/><stop offset=".55" stop-color="#20242b"/><stop offset="1" stop-color="#111318"/></linearGradient>
        <linearGradient id="silver" x1="0" y1="0" x2="1" y2="1"><stop stop-color="#777f8d"/><stop offset=".48" stop-color="#ffffff"/><stop offset="1" stop-color="#8d96a5"/></linearGradient>
        <linearGradient id="panel" x2="0" y2="1"><stop stop-color="#ffffff" stop-opacity=".075"/><stop offset="1" stop-color="#ffffff" stop-opacity=".018"/></linearGradient>
        <linearGradient id="bar" x2="1"><stop stop-color="#7c8594"/><stop offset="1" stop-color="#f4f6fa"/></linearGradient>
        <radialGradient id="glow"><stop stop-color="#aeb8c8" stop-opacity=".22"/><stop offset="1" stop-color="#aeb8c8" stop-opacity="0"/></radialGradient>
        <clipPath id="avatarClip"><circle cx="233" cy="330" r="145"/></clipPath>
      </defs>
      <rect width="1200" height="660" fill="url(#bg)"/>
      <circle cx="240" cy="330" r="360" fill="url(#glow)"/>
      <circle cx="1110" cy="0" r="360" fill="url(#glow)" opacity=".65"/>
      {"".join(wave_paths)}
      <rect x="34" y="34" width="1132" height="592" rx="42" fill="url(#panel)" stroke="#ffffff" stroke-opacity=".19" stroke-width="2"/>
      <path d="M75 35 H1125" stroke="#ffffff" stroke-opacity=".10"/>
      {ring}
      <circle cx="233" cy="330" r="145" fill="#292e37"/>
      {avatar}
      {badge}
      <text x="470" y="105" class="eyebrow">TWARAGA  /  PROFILE</text>
      <text x="468" y="196" class="name">{safe_name}</text>
      <text x="470" y="239" class="username">{safe_user}</text>
      <rect x="468" y="270" width="auto" height="0" fill="none"/>
      <rect x="468" y="270" width="{max(180, min(520, len(rank)*17+54))}" height="54" rx="27" fill="url(#silver)"/>
      <text x="494" y="306" class="rank">{safe_rank}</text>
      <path d="M468 354 H1120" stroke="#ffffff" stroke-opacity=".14"/>
      {"".join(stat_svg)}
      <text x="470" y="526" class="next">{("До " if next_name else "") + safe_next}</text>
      <text x="1118" y="526" class="percent" text-anchor="end">{pct}%</text>
      <rect x="470" y="548" width="648" height="12" rx="6" fill="#ffffff" fill-opacity=".13"/>
      <rect x="470" y="548" width="{648*progress:.1f}" height="12" rx="6" fill="url(#bar)"/>
      <text x="470" y="594" class="foot">{"Рамка активности открыта" if framed else f"До рамки активности: {min(days, FRAME_DAYS)}/{FRAME_DAYS} дней"}</text>
      <style>
        text {{ font-family: "PT Sans", "DejaVu Sans", Arial, sans-serif; }}
        .eyebrow {{ fill:#a4adbb; font-size:20px; font-weight:700; letter-spacing:6px; }}
        .name {{ fill:#f5f6f8; font-size:66px; font-weight:700; }}
        .username {{ fill:#aab2bf; font-size:29px; }}
        .rank {{ fill:#202329; font-size:25px; font-weight:700; }}
        .value {{ fill:#f5f6f8; font-size:43px; font-weight:700; }}
        .label {{ fill:#9ea7b5; font-size:15px; font-weight:700; letter-spacing:2px; }}
        .next {{ fill:#c2c9d3; font-size:22px; }}
        .percent {{ fill:#f5f6f8; font-size:22px; font-weight:700; }}
        .foot {{ fill:#9ea7b5; font-size:18px; }}
      </style>
    </svg>'''
    try:
        import cairosvg
        return cairosvg.svg2png(bytestring=svg.encode("utf-8"), output_width=W, output_height=H)
    except Exception:
        # No native Cairo on some BotHost containers: use the same vector-card transport renderer.
        from .vector import render_card
        body = (
            f"Пользователь: {name}\\n"
            f"Статус: {rank}\\n"
            f"Ордеров: {orders}\\n"
            f"Оборот: {fmt(turnover)}\\n"
            f"Лучший ордер: {fmt(best)}\\n"
            f"Активность: {days} дней\\n"
            f"Прогресс: {pct}%"
        )
        return render_card("ПРОФИЛЬ", body)
