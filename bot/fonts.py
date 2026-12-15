"""Поиск шрифта с кириллицей для карточки. Если в системе нет — один раз скачивается PT Sans Bold (OFL)."""
import logging
import pathlib
import shutil
import subprocess
import urllib.request

from PIL import Image, ImageDraw, ImageFont

log = logging.getLogger(__name__)
ROOT = pathlib.Path(__file__).resolve().parent.parent
FONT_DIR = ROOT / "assets" / "fonts"
CACHE = FONT_DIR / "PTSans-Bold.ttf"
CACHE_REGULAR = FONT_DIR / "PTSans-Regular.ttf"
MANROPE_VARIABLE = FONT_DIR / "Manrope[wght].ttf"
MANROPE_URL = "https://raw.githubusercontent.com/google/fonts/main/ofl/manrope/Manrope%5Bwght%5D.ttf"
URLS = {
    True: ("https://raw.githubusercontent.com/google/fonts/97b86ff6f36da243cc5de16185f9e82eebec2970/"
           "ofl/ptsans/PT_Sans-Web-Bold.ttf"),
    False: ("https://raw.githubusercontent.com/google/fonts/97b86ff6f36da243cc5de16185f9e82eebec2970/"
            "ofl/ptsans/PT_Sans-Web-Regular.ttf"),
}
CANDIDATES = {
    True: [
        CACHE,
        ROOT / "assets" / "fonts" / "Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
        "/usr/share/fonts/opentype/noto/NotoSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
        "C:/Windows/Fonts/segoeuib.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        "/Library/Fonts/Arial Bold.ttf",
    ],
    False: [
        CACHE_REGULAR,
        "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
        "/usr/share/fonts/opentype/noto/NotoSans-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/TTF/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
        "C:/Windows/Fonts/segoeui.ttf",
        "C:/Windows/Fonts/arial.ttf",
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/Library/Fonts/Arial.ttf",
    ],
}
_found: dict[bool, str] = {}


def has_cyrillic(path) -> bool:
    """Шрифт реально рисует кириллицу (а не «квадратики» .notdef)."""
    try:
        f = ImageFont.truetype(str(path), 40)

        def raster(txt: str) -> bytes:
            im = Image.new("L", (240, 70), 0)
            ImageDraw.Draw(im).text((4, 4), txt, font=f, fill=255)
            return im.tobytes()

        return raster("ЖЯщ") != raster("\ue000\ue000\ue000") and raster("Ж") != raster("Я")
    except Exception:
        return False


def _system_via_fc(bold: bool) -> str | None:
    if not shutil.which("fc-match"):
        return None
    try:
        weight = "bold" if bold else "regular"
        out = subprocess.run(
            ["fc-match", "-f", "%{file}", f"sans:{weight}:lang=ru"],
            capture_output=True, text=True, timeout=5
        ).stdout.strip()
        return out or None
    except Exception:
        return None


def ensure(bold: bool = True) -> str | None:
    """Return a font path with Cyrillic glyphs; prefer Manrope variable for both weights."""
    if bold in _found:
        return _found[bold]
    if MANROPE_VARIABLE.is_file() and has_cyrillic(MANROPE_VARIABLE):
        _found[bold] = str(MANROPE_VARIABLE)
        return _found[bold]
    try:
        FONT_DIR.mkdir(parents=True, exist_ok=True)
        log.info("Загружаю Manrope Variable…")
        with urllib.request.urlopen(MANROPE_URL, timeout=30) as response:
            MANROPE_VARIABLE.write_bytes(response.read())
        if has_cyrillic(MANROPE_VARIABLE):
            _found[bold] = str(MANROPE_VARIABLE)
            return _found[bold]
    except Exception as ex:
        log.warning("Не удалось загрузить Manrope: %s", ex)
    paths = [*CANDIDATES[bold], _system_via_fc(bold)]
    for path in paths:
        if path and pathlib.Path(path).is_file() and has_cyrillic(path):
            _found[bold] = str(path)
            return _found[bold]
    # Загружаем нужное начертание отдельно: regular не должен незаметно
    # подменяться жирным — это ломает иерархию и утяжеляет карточку.
    target = CACHE if bold else CACHE_REGULAR
    try:
        FONT_DIR.mkdir(parents=True, exist_ok=True)
        log.info("Загружаю PT Sans %s…", "Bold" if bold else "Regular")
        with urllib.request.urlopen(URLS[bold], timeout=30) as response:
            target.write_bytes(response.read())
        if has_cyrillic(target):
            _found[bold] = str(target)
            return _found[bold]
    except Exception as ex:
        log.warning("Не удалось загрузить PT Sans %s: %s", "Bold" if bold else "Regular", ex)
    return None


def load(size: int, bold: bool = True, weight: int | str | None = None):
    """Load a Cyrillic font at a deliberate typographic weight.

    Variable Manrope gets its real 400–800 axis value. Static fallback fonts
    retain the old regular/bold selection, so existing callers stay compatible.
    """
    weights = {
        "regular": 400, "book": 400, "normal": 400,
        "medium": 500, "semibold": 600, "semi-bold": 600,
        "bold": 700, "extrabold": 800, "extra-bold": 800,
    }
    if isinstance(weight, str):
        weight = weights.get(weight.casefold().replace(" ", ""), 700 if bold else 400)
    if weight is None:
        weight = 700 if bold else 400
    weight = max(400, min(800, int(weight)))
    path = ensure(weight >= 600)
    if not path:
        raise RuntimeError("нет шрифта с кириллицей")
    font = ImageFont.truetype(path, size)
    if pathlib.Path(path) == MANROPE_VARIABLE:
        try:
            axes = font.get_variation_axes()
            values = []
            for axis in axes:
                name = str(axis.get("name", "")).casefold()
                values.append(weight if "weight" in name else axis.get("default", 0))
            font.set_variation_by_axes(values)
        except (AttributeError, OSError, ValueError):
            pass
    return font
