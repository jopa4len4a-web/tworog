import re
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from .config import cfg, CURRENCY

NB = "\u00a0"


def fmt(x: float, nd: int = 2) -> str:
    s = f"{x:,.{nd}f}".replace(",", NB)
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s


def money(x: float) -> str:
    return f"{fmt(x)} {CURRENCY}"


def bar(p: float, n: int = 10) -> str:
    k = max(0, min(n, round(p * n)))
    return "▰" * k + "▱" * (n - k)


def to_float(s: str) -> float:
    return float(s.replace(NB, "").replace(" ", "").replace(",", "."))


# ---------- парсинг ордеров ----------
KW = re.compile(r"(?<!\w)(хав|хочу|куплю|беру|buy)(?!\w)", re.I)
AMT = re.compile(r"(?<![\w.,])(\d+(?:[.,]\d+)?)\s*(к|k|тыс)?(?!\w)", re.I)
CLOSE_RE = re.compile(r"^\s*\+\s*(\d[\d\s]*(?:[.,]\d+)?)?\s*(?:ton|тон)?\s*$", re.I)
CALC_RE = re.compile(
    r"^\s*(\d[\d\s]*(?:[.,]\d+)?)\s*([/*×xх+\-])\s*(\d[\d\s]*(?:[.,]\d+)?)\s*$", re.I)


def parse_offer(text: str, max_pos: int = 5) -> list[tuple[float, str]]:
    if not KW.search(text):
        return []
    out = []
    for line in text.splitlines():
        m = AMT.search(line)
        if not m:
            continue
        amount = to_float(m.group(1)) * (1000 if m.group(2) else 1)
        if amount <= 0 or amount > 1_000_000:
            continue
        rest = line[:m.start()] + " " + line[m.end():]
        rest = KW.sub(" ", rest)
        rest = re.sub(r"(?<!\w)(ton|тон)(?!\w)", " ", rest, flags=re.I)
        out.append((amount, " ".join(rest.split())))
    return out[:max_pos]


def parse_close(text: str) -> tuple[bool, float | None]:
    m = CLOSE_RE.match(text)
    if not m:
        return False, None
    return True, (to_float(m.group(1)) if m.group(1) else None)


def parse_calc(text: str) -> float | None:
    m = CALC_RE.match(text)
    if not m:
        return None
    a, op, b = to_float(m.group(1)), m.group(2), to_float(m.group(3))
    try:
        if op == "/":
            return a / b
        if op in "*×xх":
            return a * b
        return a + b if op == "+" else a - b
    except ZeroDivisionError:
        return None


# ---------- ранги ----------
# (название, мин. ордеров, мин. оборот TON)
RANKS = [
    ("Участник", 0, 0),
    ("Buyer", 1, 0),
    ("Big buyer", 1, 100),
    ("Premium buyer", 1, 500),
    ("Alliance buyer", 1, 2000),
]


def rank_for(orders: int, turnover: float, override: str | None = None):
    """-> (название, следующий ранг | None, прогресс 0..1, сколько TON осталось)"""
    if override:
        return override, None, 1.0, 0.0
    idx = 0
    for i, (_, mo, mt) in enumerate(RANKS):
        if orders >= mo and turnover >= mt:
            idx = i
    if idx == len(RANKS) - 1:
        return RANKS[idx][0], None, 1.0, 0.0
    nxt = RANKS[idx + 1]
    lo = RANKS[idx][2]
    need = nxt[2]
    if need <= lo:  # переход по числу ордеров
        return RANKS[idx][0], nxt[0], 0.0, 0.0
    return RANKS[idx][0], nxt[0], min(1.0, (turnover - lo) / (need - lo)), max(0.0, need - turnover)


# ---------- время ----------
def tz() -> ZoneInfo:
    return ZoneInfo(cfg.tz)


def day_str(ts: float | None = None) -> str:
    return datetime.fromtimestamp(ts or time.time(), tz()).strftime("%Y-%m-%d")


def period_since(period: str) -> int:
    now = datetime.now(tz())
    if period == "day":
        return int(now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
    if period == "week":
        return int(time.time() - 7 * 86400)
    if period == "month":
        return int(time.time() - 30 * 86400)
    return 0
