from html import escape

from .config import CURRENCY, FRAME_DAYS
from .emoji import e
from .utils import bar, fmt, money, rank_for


def name_of(row) -> str:
    return escape(row["name"] or (("@" + row["username"]) if row["username"] else str(row["user_id"])))


def handle(row) -> str:
    return f"@{escape(row['username'])}" if row["username"] else name_of(row)


def offer_text(positions, ttl_min: int, status: str = "open", order_id: int | None = None) -> str:
    lines = []
    for i, (amount, comment) in enumerate(positions, 1):
        l = f"{i}. <b>{money(amount)}</b>"
        if comment:
            l += f"\nКомментарий · {escape(comment)}"
        lines.append(l)
    body = f"<blockquote>{chr(10).join(lines)}</blockquote>"
    head = f"{e('card')} <u>Принято позиций · {len(positions)}</u>"
    if status == "open":
        return f"{head}\n{body}\n<i>{e('clock')} Действует {ttl_min} минут</i>"
    if status == "closed":
        return f"{head}\n{body}\n{e('check')} <b>Закрыто</b>" + (f" · #{order_id}" if order_id else "")
    if status == "cancelled":
        return f"{head}\n{body}\n{e('cross')} <i>Отменено</i>"
    return f"{head}\n{body}\n{e('hourglass')} <i>Время вышло</i>"


def order_closed_text(*, buyer, seller, amount: float, st: dict, rank_name: str, nxt, left: float,
                      prog: float, ref: str) -> str:
    t = (f"{e('coin')} <b>{name_of(buyer)}</b>  <code>+{fmt(amount)}</code>\n"
         f"<blockquote>{e('ton')} {handle(seller)} — зачтено <b>{money(amount)}</b></blockquote>\n"
         f"{e('star')} Статус: <u>{escape(rank_name)}</u>\n"
         f"{e('list')} Закрыто ордеров: <b>{st['b_orders']}</b>\n"
         f"{e('card')} Сумма ордеров: <b>{money(st['b_sum'])}</b>\n")
    if nxt:
        t += f"{e('chart')} {bar(prog)} до <b>{escape(nxt)}</b>" + (f" · ещё {money(left)}" if left else "") + "\n"
    t += (f"\n{e('photo')} Селлеру: отправьте боту в личку фото закрытого ордера "
          f"с подписью <code>/proof {ref}</code>")
    return t


def awards(st: dict) -> list[str]:
    a = []
    if st["b_orders"] >= 1: a.append("Первый ордер")
    if st["b_orders"] >= 10: a.append("10 ордеров")
    if st["b_sum"] >= 100: a.append(f"Оборот 100 {CURRENCY}")
    if st["b_sum"] >= 1000: a.append(f"Оборот 1 000 {CURRENCY}")
    if st["s_orders"] >= 1: a.append("Первая сделка селлера")
    if st["days"] >= FRAME_DAYS: a.append("Рамка активности")
    return a


def profile_caption(row, st: dict) -> str:
    rank_name, *_ = rank_for(st["b_orders"], st["b_sum"], row["rank_override"])
    t = f"{e('shield')} <b>{name_of(row)}</b>\n"
    if row["username"]:
        t += f"@{escape(row['username'])}\n"
    t += f"{e('user')} <i>{escape(rank_name)}</i>\n\n"
    t += (f"<blockquote>{e('list')} Закрыто ордеров  <b>{st['b_orders']}</b>\n"
          f"{e('coin')} Оборот  <b>{money(st['b_sum'])}</b>")
    if st["s_orders"]:
        t += (f"\n{e('bolt')} Как селлер  <b>{st['s_orders']}</b> · <b>{money(st['s_sum'])}</b>")
    t += "</blockquote>\n\n<u>Награды</u>\n"
    aw = awards(st)
    t += "\n".join(f"{e('star')} <i>{a}</i>" for a in aw) if aw else "<i>пока пусто</i>"
    if st["days"] >= FRAME_DAYS:
        t += f"\n\n{e('check')} Рамка активности открыта"
    else:
        t += f"\n\n{e('chart')} До рамки  <b>{st['days']}/{FRAME_DAYS}</b> активных дней"
    return t


PERIODS = [("day", "Сегодня"), ("week", "Неделя"), ("month", "Месяц"), ("all", "Всё время")]
MEDALS = ["🥇", "🥈", "🥉"]


def stats_text(blocks: list[tuple[str, dict]], open_offers: int) -> str:
    t = f"{e('chart')} <b>Статистика</b>\n\n"
    for title, s in blocks:
        avg = s["turnover"] / s["orders"] if s["orders"] else 0
        t += (f"<b>{title}</b>\n<blockquote>{e('list')} Ордеров: <b>{s['orders']}</b> · "
              f"{e('user')} Покупателей: <b>{s['users']}</b>\n"
              f"{e('coin')} Оборот: <b>{money(s['turnover'])}</b> · ср. чек <b>{money(avg)}</b></blockquote>\n")
    return t + f"\n{e('fire')} Открытых позиций сейчас: <b>{open_offers}</b>"


def top_text(rows, period: str, role: str) -> str:
    title = dict(PERIODS)[period]
    who = "покупателей" if role == "buyer" else "селлеров"
    t = f"{e('trophy')} <b>Топ {who}</b> · {title}\n\n"
    if not rows:
        return t + "<i>Пока никого — закрой первый ордер!</i>"
    lead = rows[0]["s"] or 1
    for i, r in enumerate(rows):
        medal = MEDALS[i] if i < 3 else f"<b>{i + 1}.</b>"
        t += (f"{medal} <b>{name_of(r)}</b>\n"
              f"      {bar(r['s'] / lead)} <b>{money(r['s'])}</b> · {r['c']} орд.\n")
    return t
