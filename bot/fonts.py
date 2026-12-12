"""Поиск шрифта с кириллицей для карточки. Если в системе нет — один раз скачивается PT Sans Bold (OFL)."""
import logging
import pathlib
import shutil
import subprocess
import urllib.request

from PIL import Image, ImageDraw, ImageFont

log = logging.getLogger(__name__)
ROOT = pathlib.Path(__file__).resolve().parent.parent
CACHE = ROOT / "assets" / "fonts" / "PTSans-Bold.ttf"
URL = ("https://raw.githubusercontent.com/google/fonts/97b86ff6f36da243cc5de16185f9e82eebec2970/"
       "ofl/ptsans/PT_Sans-Web-Bold.ttf")
CANDIDATES = [
    CACHE,
    ROOT / "assets" / "fonts" / "Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
    "/usr/share/fonts/opentype/noto/NotoSans-Bold.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
    "C:/Windows/Fonts/segoeuib.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/Library/Fonts/Arial Bold.ttf",
]
_found: str | None = None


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


def _system_via_fc() -> str | None:
    if not shutil.which("fc-match"):
        return None
    try:
        out = subprocess.run(["fc-match", "-f", "%{file}", "sans:bold:lang=ru"], capture_output=True,
                             text=True, timeout=5).stdout.strip()
        return out or None
    except Exception:
        return None


def ensure() -> str | None:
    """Путь к подходящему шрифту (ищет, при необходимости скачивает). None — шрифта нет."""
    global _found
    if _found:
        return _found
    paths = [*CANDIDATES, _system_via_fc()]
    for p in paths:
        if p and pathlib.Path(p).exists() and has_cyrillic(p):
            _found = str(p)
            return _found
    try:
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        log.info("Скачиваю шрифт для карточки профиля…")
        with urllib.request.urlopen(URL, timeout=30) as r:
            CACHE.write_bytes(r.read())
        if has_cyrillic(CACHE):
            _found = str(CACHE)
            return _found
    except Exception as ex:
        log.warning("Не удалось скачать шрифт: %s", ex)
    return None


def load(size: int):
    path = ensure()
    if not path:
        raise RuntimeError("нет шрифта с кириллицей")
    return ImageFont.truetype(path, size)
