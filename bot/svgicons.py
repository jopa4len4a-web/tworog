"""Графитовые иконки для премиум-эмодзи в виде SVG (128×128). Растеризация — cairosvg (если есть).

Экспорт исходников:  python -m bot.svgicons assets/svg
"""
import pathlib
import sys

PLATE = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128" width="128" height="128">'
    '<defs>'
    '<linearGradient id="p" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#5a5f69"/>'
    '<stop offset="1" stop-color="#1a1c20"/></linearGradient>'
    '<linearGradient id="r" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#a6adb9"/>'
    '<stop offset="1" stop-color="#34373e"/></linearGradient>'
    '<linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ffffff"/>'
    '<stop offset="1" stop-color="#a9b0bc"/></linearGradient>'
    '</defs>'
    '<rect x="4" y="4" width="120" height="120" rx="30" fill="url(#p)" stroke="url(#r)" stroke-width="2.5"/>'
    '<path d="M16 38 C16 22 28 10 44 10 H84 C100 10 112 22 112 38 C90 26 38 26 16 38 Z" '
    'fill="#ffffff" fill-opacity="0.10"/>'
    '<g transform="translate(0 3)" opacity="0.5">{shadow}</g>'
    '{glyph}'
    '</svg>'
)

P, D = "url(#g)", "#23262b"        # цвет глифа / «вырез»
S = "#000000"                      # цвет тени


def _stroke(d, w=9, extra=""):
    return f'<path d="{d}" fill="none" stroke="{{P}}" stroke-width="{w}" stroke-linecap="round" stroke-linejoin="round" {extra}/>'


GLYPHS = {
    "check": _stroke("M34 66 L56 88 L96 42", 13),
    "cross": _stroke("M40 40 L88 88 M88 40 L40 88", 12),
    "star": ('<polygon points="64,30 72.8,53.9 98.2,54.9 78.3,70.6 85.2,95.1 64,81 42.8,95.1 49.7,70.6 '
             '29.8,54.9 55.2,53.9" fill="{P}" stroke="{P}" stroke-width="5" stroke-linejoin="round"/>'),
    "coin": ('<circle cx="64" cy="64" r="34" fill="none" stroke="{P}" stroke-width="9"/>'
             '<circle cx="64" cy="64" r="13" fill="{P}"/>'),
    "usdt": ('<path d="M86 39 C78 31 69 28 59 29 C46 30 39 38 40 49 C41 60 52 62 64 65 C78 68 88 72 87 84 C86 97 74 103 59 101 C48 100 39 95 33 87" '
             'fill="none" stroke="{P}" stroke-width="9" stroke-linecap="round" stroke-linejoin="round"/>'
             '<path d="M57 18 V110 M71 18 V110" fill="none" stroke="{P}" stroke-width="6.5" stroke-linecap="round"/>'),
    # Призовые места: металлические медали с отдельным цветом и номером.
    "place1": ('<path d="M45 22 L64 49 L83 22 L77 57 H51 Z" fill="#d7a83e" stroke="#f5d77d" stroke-width="3"/>'
               '<path d="M48 91 L54 67 H74 L80 91 L64 82 Z" fill="#a97820"/>'
               '<circle cx="64" cy="68" r="25" fill="#d6a43a" stroke="#ffe39a" stroke-width="4"/>'
               '<circle cx="64" cy="68" r="19" fill="#80551d" stroke="#f8d77d" stroke-width="2"/>'
               '<text x="64" y="77" text-anchor="middle" font-family="DejaVu Sans,sans-serif" font-size="27" font-weight="800" fill="#fff1c4">1</text>'),
    "place2": ('<path d="M45 22 L64 49 L83 22 L77 57 H51 Z" fill="#c3cad4" stroke="#f3f5f8" stroke-width="3"/>'
               '<path d="M48 91 L54 67 H74 L80 91 L64 82 Z" fill="#747e8c"/>'
               '<circle cx="64" cy="68" r="25" fill="#b7c0cc" stroke="#f4f6fa" stroke-width="4"/>'
               '<circle cx="64" cy="68" r="19" fill="#58616d" stroke="#e0e5ec" stroke-width="2"/>'
               '<text x="64" y="77" text-anchor="middle" font-family="DejaVu Sans,sans-serif" font-size="27" font-weight="800" fill="#f5f7fa">2</text>'),
    "place3": ('<path d="M45 22 L64 49 L83 22 L77 57 H51 Z" fill="#bd8055" stroke="#e8b18b" stroke-width="3"/>'
               '<path d="M48 91 L54 67 H74 L80 91 L64 82 Z" fill="#805238"/>'
               '<circle cx="64" cy="68" r="25" fill="#ad7048" stroke="#e8b18b" stroke-width="4"/>'
               '<circle cx="64" cy="68" r="19" fill="#65412f" stroke="#d89a70" stroke-width="2"/>'
               '<text x="64" y="77" text-anchor="middle" font-family="DejaVu Sans,sans-serif" font-size="27" font-weight="800" fill="#ffe1ca">3</text>'),
    "rub": _stroke("M50 90 V38 H68 A14 14 0 0 1 68 66 H50 M43 78 H72", 9),
    "list": ('<rect x="38" y="30" width="52" height="68" rx="9" fill="none" stroke="{P}" stroke-width="7"/>'
             '<rect x="52" y="22" width="24" height="14" rx="5" fill="{P}"/>'
             + _stroke("M50 56 H78 M50 70 H78 M50 84 H66", 6)),
    "card": ('<rect x="28" y="38" width="72" height="52" rx="10" fill="{P}"/>'
             '<rect x="28" y="50" width="72" height="11" fill="{D}"/>'
             '<rect x="38" y="72" width="20" height="7" rx="3.5" fill="{D}"/>'),
    "shield": ('<path d="M64 26 L95 38 V62 C95 80 81 93 64 102 C47 93 33 80 33 62 V38 Z" fill="{P}" '
               'stroke="{P}" stroke-width="4" stroke-linejoin="round"/>'
               '<path d="M50 62 L60 72 L79 50" fill="none" stroke="{D}" stroke-width="8" '
               'stroke-linecap="round" stroke-linejoin="round"/>'),
    "crown": ('<path d="M30 88 L26 46 L48 64 L64 36 L80 64 L102 46 L98 88 Z" fill="{P}" stroke="{P}" '
              'stroke-width="5" stroke-linejoin="round"/>'
              '<rect x="30" y="92" width="68" height="9" rx="4.5" fill="{P}"/>'),
    "clock": ('<circle cx="64" cy="64" r="34" fill="none" stroke="{P}" stroke-width="8"/>'
              + _stroke("M64 42 V64 L80 74", 8)),
    "chart": _stroke("M30 88 L52 64 L68 76 L98 40", 9) + _stroke("M82 38 H100 V56", 9),
    "medal": (_stroke("M46 24 L64 52 L82 24", 9)
              + '<circle cx="64" cy="78" r="24" fill="{P}"/>'
              '<circle cx="64" cy="78" r="12" fill="none" stroke="{D}" stroke-width="6"/>'),
    "user": ('<circle cx="64" cy="48" r="16" fill="{P}"/>'
             '<path d="M34 98 C34 76 48 68 64 68 C80 68 94 76 94 98 Z" fill="{P}"/>'),
    "fire": ('<path d="M64 24 C70 44 92 52 92 76 C92 92 80 102 64 102 C48 102 36 92 36 76 C36 62 44 56 '
             '48 44 C54 52 56 56 60 56 C62 46 60 34 64 24 Z" fill="{P}"/>'
             '<path d="M64 70 C70 78 76 82 76 90 C76 96 70 100 64 100 C58 100 52 96 52 90 C52 82 60 78 '
             '64 70 Z" fill="{D}"/>'),
    "trophy": ('<path d="M44 28 H84 V54 C84 68 74 76 64 76 C54 76 44 68 44 54 Z" fill="{P}"/>'
               + _stroke("M44 36 H32 C32 52 38 58 46 60 M84 36 H96 C96 52 90 58 82 60", 6)
               + '<rect x="58" y="76" width="12" height="14" fill="{P}"/>'
               '<rect x="44" y="90" width="40" height="10" rx="5" fill="{P}"/>'),
    "photo": ('<rect x="26" y="44" width="76" height="52" rx="12" fill="{P}"/>'
              '<path d="M48 44 L53 34 H75 L80 44 Z" fill="{P}"/>'
              '<circle cx="64" cy="70" r="15" fill="{D}"/><circle cx="64" cy="70" r="8" fill="{P}"/>'),
    "hourglass": (_stroke("M40 28 H88 M40 100 H88", 9)
                  + '<path d="M46 32 H82 C82 52 64 58 64 64 C64 70 82 76 82 96 H46 C46 76 64 70 64 64 '
                  'C64 58 46 52 46 32 Z" fill="{P}"/>'),
    "calc": ('<rect x="38" y="26" width="52" height="76" rx="10" fill="none" stroke="{P}" stroke-width="7"/>'
             '<rect x="47" y="35" width="34" height="14" rx="4" fill="{P}"/>'
             + "".join(f'<circle cx="{x}" cy="{y}" r="4.5" fill="{{P}}"/>'
                       for y in (66, 82) for x in (52, 64, 76))),
    "bolt": ('<path d="M72 24 L38 70 H60 L54 104 L90 56 H68 Z" fill="{P}" stroke="{P}" stroke-width="4" '
             'stroke-linejoin="round"/>'),
    "swap": _stroke("M34 50 H92 M78 36 L94 50 L78 64", 9) + _stroke("M94 80 H36 M50 66 L34 80 L50 94", 9),
    "ban": ('<circle cx="64" cy="64" r="34" fill="none" stroke="{P}" stroke-width="9"/>'
            + _stroke("M40 88 L88 40", 9)),
    "mute": ('<path d="M28 54 H44 L64 36 V92 L44 74 H28 Z" fill="{P}" stroke="{P}" stroke-width="3" '
             'stroke-linejoin="round"/>' + _stroke("M78 52 L98 76 M98 52 L78 76", 7)),
    "chat": ('<path d="M30 40 C30 32 36 28 44 28 H84 C92 28 98 32 98 40 V66 C98 74 92 80 84 80 H62 '
             'L44 98 V80 C36 80 30 74 30 66 Z" fill="{P}"/>'
             '<circle cx="50" cy="54" r="5" fill="{D}"/><circle cx="64" cy="54" r="5" fill="{D}"/>'
             '<circle cx="78" cy="54" r="5" fill="{D}"/>'),
}


def svg(name: str) -> str:
    g = GLYPHS[name]
    return PLATE.format(glyph=g.format(P=P, D=D), shadow=g.format(P=S, D=S))


def _rasterizer():
    try:
        import cairosvg
        return lambda s, px: cairosvg.svg2png(bytestring=s.encode(), output_width=px, output_height=px)
    except Exception:
        pass
    try:
        import resvg_py
        return lambda s, px: bytes(resvg_py.svg_to_bytes(svg_string=s, width=px, height=px))
    except Exception:
        return None


def render_all(px: int = 100) -> dict[str, bytes]:
    """PNG 100×100 для каждой иконки. Пусто — если в системе нет растеризатора SVG."""
    r = _rasterizer()
    if not r:
        return {}
    out = {}
    for k in GLYPHS:
        try:
            out[k] = r(svg(k), px)
        except Exception:
            continue
    return out


def export(dst: str):
    d = pathlib.Path(dst)
    d.mkdir(parents=True, exist_ok=True)
    for k in GLYPHS:
        (d / f"{k}.svg").write_text(svg(k), "utf-8")
    print(f"{len(GLYPHS)} svg -> {d}")


if __name__ == "__main__":
    export(sys.argv[1] if len(sys.argv) > 1 else "assets/svg")
