"""Балансы селлеров = что каждый селлер закрыл в чате (отчёт по ордерам, не внутренний счёт)."""
from html import escape

from .db import DB
from .emoji import e
from .texts import PERIODS
from .utils import bar, money

MAX_ROWS = 25


async def seller_balances(db: DB, chat_id: int, ids: list[int], since: int) -> dict:
    if not ids:
        return {}
    q = ",".join("?" * len(ids))
    rows = await db._all(
        "SELECT seller_id, COUNT(*) c, COALESCE(SUM(amount),0) s, "
        "COALESCE(SUM(CASE WHEN verified=1 THEN amount ELSE 0 END),0) v "
        f"FROM orders WHERE status='ok' AND chat_id=? AND closed_at>=? AND seller_id IN ({q}) "
        "GROUP BY seller_id", [chat_id, since, *ids])
    return {r["seller_id"]: r for r in rows}


def balances_text(sellers: list[tuple[int, str, str | None]], data: dict, period: str) -> str:
    title = dict(PERIODS)[period]

    def val(uid, k):
        return data[uid][k] if uid in data else 0

    ranked = sorted(sellers, key=lambda s: -val(s[0], "s"))
    lead = max((val(s[0], "s") for s in ranked), default=0) or 1
    t = f"{e('coin')} <b>Балансы селлеров</b> · {title}\n\n"
    for i, (uid, name, un) in enumerate(ranked[:MAX_ROWS], 1):
        s, c, v = val(uid, "s"), val(uid, "c"), val(uid, "v")
        who = escape(name) + (f" · @{escape(un)}" if un else "")
        t += (f"<b>{i}. {who}</b>\n<blockquote>{bar(s / lead)} <b>{money(s)}</b> · {c} орд.\n"
              f"{e('check')} {money(v)} с proof · {e('hourglass')} {money(s - v)} без proof</blockquote>\n")
    if len(ranked) > MAX_ROWS:
        t += f"<i>…и ещё {len(ranked) - MAX_ROWS}</i>\n"
    ts = sum(val(s[0], "s") for s in sellers)
    tv = sum(val(s[0], "v") for s in sellers)
    tc = sum(val(s[0], "c") for s in sellers)
    return t + f"\n{e('chart')} Итого: <b>{money(ts)}</b> · {tc} орд. · с proof {money(tv)}"
