import re
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from .config import CURRENCY, RUB, cfg
from .emoji import e

NB = "\u00a0"


# ---------- форматирование ----------
def fmt(x: float, nd: int = 2) -> str:
    s = f"{x:,.{nd}f}".replace(",", NB)
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s


def money(x: float) -> str:
    """Сумма в USDT."""
    return f"{fmt(x)} {e('usdt')} {CURRENCY}"


def rub(x: float) -> str:
    return f"{fmt(x, 0)} {RUB}"


def bar(p: float, n: int = 10) -> str:
    k = max(0, min(n, round(p * n)))
    return "▰" * k + "▱" * (n - k)


def to_float(s: str) -> float:
    return float(s.replace(NB, "").replace(" ", "").replace(",", "."))


# ---------- парсинг «хав» ----------
KW = re.compile(r"(?<!\w)(хав|хочу|куплю|беру|buy)(?!\w)", re.I)
_NUM = r"\d+(?:[.,]\d+)?"
_SUF = r"(?:к|k|тыс)"
_N = rf"(?P<{{0}}>{_NUM})\s*(?P<{{0}}s>{_SUF})?"
_DASH = r"\s*[-–—]\s*"
RANGE_RE = re.compile(
    rf"(?<![\w.,])(?:от\s*)?{_N.format('a')}(?:{_DASH}|\s*до\s*){_N.format('b')}(?!\w)", re.I)
UPTO_RE = re.compile(rf"(?<![\w.,])до\s*{_N.format('a')}(?!\w)", re.I)
SINGLE_RE = re.compile(rf"(?<![\w.,]){_N.format('a')}(?!\w)", re.I)
PAY_WORDS = re.compile(r"(?<!\w)(ton|тон|usdt|руб\w*|₽|р)(?!\w)", re.I)


def _val(num: str, suf: str | None) -> float:
    return to_float(num) * (1000 if suf else 1)


def parse_amounts(line: str) -> tuple[float | None, float, str] | None:
    """-> (min | None, max, остаток строки). None-min означает «до max»."""
    m = RANGE_RE.search(line)
    if m:
        lo, hi = _val(m["a"], m["as"]), _val(m["b"], m["bs"])
        if m["as"] is None and m["bs"] and lo < 100:      # «3-5к» -> 3000–5000
            lo *= 1000
        if lo > hi:
            lo, hi = hi, lo
        rest = line[:m.start()] + " " + line[m.end():]
        return lo, hi, rest
    m = UPTO_RE.search(line) or SINGLE_RE.search(line)
    if m:
        hi = _val(m["a"], m["as"])
        return None, hi, line[:m.start()] + " " + line[m.end():]
    return None


def parse_offer(text: str, max_pos: int = 5) -> list[tuple[float | None, float, str]]:
    """«хав 3000-3500 qr» или «/hav 3000-3500 qr» -> позиция."""
    text = re.sub(r"^\s*/hav(?:@\w+)?\b", "хав", text, count=1, flags=re.I)
    if not KW.search(text):
        return []
    out = []
    for line in text.splitlines():
        line = re.sub(r"(?<=\d)[ \u00a0](?=\d{3}(?!\d))", "", line)   # «5 000» -> «5000»
        got = parse_amounts(line)
        if not got:
            continue
        lo, hi, rest = got
        if hi <= 0 or hi > 10_000_000:
            continue
        rest = KW.sub(" ", rest)
        rest = re.sub(r"(?<!\w)до(?!\w)", " ", rest, flags=re.I)
        rest = PAY_WORDS.sub(" ", rest)
        # Payment note is deliberately short: offers are displayed in compact
        # group messages and should never crowd out the amount or timer.
        out.append((lo, hi, " ".join(rest.split())[:80]))
    return out[:max_pos]


def paginate_text_blocks(blocks: list[str], max_units: int = 3500,
                         max_lines: int = 48) -> list[list[str]]:
    """Split preformatted blocks under Telegram's message length and line budgets."""
    pages: list[list[str]] = []
    current: list[str] = []
    units = 0
    lines = 0

    for block in blocks:
        block_units = len(block.encode("utf-16-le")) // 2
        block_lines = len(block.splitlines()) + 1
        if block_units > max_units:
            raise ValueError("A single formatted block exceeds the Telegram message budget")
        if current and (units + block_units + 2 > max_units or lines + block_lines > max_lines):
            pages.append(current)
            current, units, lines = [], 0, 0
        current.append(block)
        units += block_units + 2
        lines += block_lines

    if current:
        pages.append(current)
    return pages


def norm_positions(raw) -> list[tuple[float | None, float, str]]:
    """Совместимо со старым форматом [amount, comment]."""
    res = []
    for p in raw:
        if len(p) == 2:
            res.append((None, float(p[0]), p[1]))
        else:
            res.append((p[0], float(p[1]), p[2]))
    return res


def range_text(lo: float | None, hi: float) -> str:
    if lo is None:
        return f"до {rub(hi)}"
    if lo == hi:
        return rub(hi)
    return f"{fmt(lo, 0)} – {rub(hi)}"


# ---------- закрытие ордера и калькулятор ----------
_CL_PLAIN = re.compile(r"^\s*\+\s*(\d+(?:[.,]\d+)?)\s*(?:usdt|юсдт|\$)?\s*$", re.I)
_CL_RATE = re.compile(r"^\s*\+\s*(\d[\d\s]*(?:[.,]\d+)?)\s*/\s*(\d+(?:[.,]\d+)?)\s*(?:usdt|юсдт|\$)?\s*$", re.I)
_CL_EMPTY = re.compile(r"^\s*\+\s*$")
CALC_RE = re.compile(
    r"^\s*(\d[\d\s]*(?:[.,]\d+)?)\s*([/*×xх])\s*(\d[\d\s]*(?:[.,]\d+)?)\s*$", re.I)


def parse_close(text: str) -> tuple[bool, float | None]:
    """«+25.1» (USDT) или «+7200/88» (₽/курс). -> (это закрытие?, сумма USDT | None)."""
    if _CL_EMPTY.match(text):
        return True, None
    m = _CL_RATE.match(text)
    if m:
        rate = to_float(m.group(2))
        return True, (to_float(m.group(1)) / rate if rate > 0 else None)
    m = _CL_PLAIN.match(text)
    if m:
        return True, to_float(m.group(1))
    return False, None


def parse_calc(text: str) -> float | None:
    m = CALC_RE.match(text)
    if not m:
        return None
    a, op, b = to_float(m.group(1)), m.group(2), to_float(m.group(3))
    if op == "/":
        return a / b if b else None
    return a * b


# ---------- ранги (по статусам Alliance) ----------
# (название, тип порога, порог USDT): order — лучший одиночный ордер, turn — общий оборот
RANKS = [
    ("Buyer", "order", 50),
    ("Big buyer", "turn", 250),
    ("Premium buyer", "turn", 500),
    ("Prestigious buyer", "turn", 1000),
    ("Batya buyer", "turn", 1500),
    ("Elite buyer", "turn", 2500),
    ("Alliance buyer", "turn", 5000),
]
BASE_RANK = "Участник"


def rank_for(best: float, turnover: float, override: str | None = None, ranks=None):
    """-> (название, след. ранг | None, прогресс 0..1, сколько осталось USDT, тип порога след. ранга)"""
    if override:
        return override, None, 1.0, 0.0, None
    ranks = list(ranks or RANKS)
    if not ranks:
        ranks = list(RANKS)
    idx = -1
    for i, (_, kind, thr) in enumerate(ranks):
        if (best if kind == "order" else turnover) >= thr:
            idx = i
    name = ranks[idx][0] if idx >= 0 else BASE_RANK
    if idx == len(ranks) - 1:
        return name, None, 1.0, 0.0, None
    nname, kind, thr = ranks[idx + 1]
    if kind == "order":
        return name, nname, min(1.0, best / thr), max(0.0, thr - best), kind
    lo = ranks[idx][2] if idx >= 0 and ranks[idx][1] == "turn" else 0
    return name, nname, min(1.0, max(0.0, (turnover - lo) / (thr - lo))), max(0.0, thr - turnover), kind


# ---------- время ----------
_DUR = re.compile(r"^(\d+)\s*(м|мин|m|ч|час|h|д|дн|d|н|нед|w)$", re.I)
_MULT = {"м": 1, "мин": 1, "m": 1, "ч": 60, "час": 60, "h": 60, "д": 1440, "дн": 1440, "d": 1440,
         "н": 10080, "нед": 10080, "w": 10080}


def parse_duration(token: str) -> int | None:
    """«30м», «2ч», «3d», «1н» -> минуты."""
    m = _DUR.match(token.strip())
    return int(m.group(1)) * _MULT[m.group(2).lower()] if m else None


def fmt_minutes(mins: int) -> str:
    if mins % 10080 == 0 and mins >= 10080:
        return f"{mins // 10080} нед"
    if mins % 1440 == 0 and mins >= 1440:
        return f"{mins // 1440} д"
    if mins % 60 == 0 and mins >= 60:
        return f"{mins // 60} ч"
    return f"{mins} мин"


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
