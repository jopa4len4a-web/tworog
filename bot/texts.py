from html import escape

from .config import CURRENCY, FRAME_DAYS
from .emoji import e
from .utils import RANKS, bar, fmt, money, range_text

PERIODS = [("day", "Сегодня"), ("week", "Неделя"), ("month", "Месяц"), ("all", "Всё время")]
MEDALS = ["🥇", "🥈", "🥉"]


def name_of(row) -> str:
    return escape(row["name"] or (("@" + row["username"]) if row["username"] else str(row["user_id"])))


def handle(row) -> str:
    return f"@{escape(row['username'])}" if row["username"] else name_of(row)


# ---------- «хав» ----------
def offer_text(positions, ttl_min: int, status: str = "open", order_id: int | None = None) -> str:
    lines = []
    for i, (lo, hi, comment) in enumerate(positions, 1):
        l = f"{i}. <b>{range_text(lo, hi)}</b>"
        if comment:
            l += f" · {escape(comment)}"
        lines.append(l)
    head = f"{e('card')} <u>Принято позиций · {len(positions)}</u>"
    if len(positions) == 1:
        lo, hi, comment = positions[0]
        head = f"{e('card')} Хав: <b>{range_text(lo, hi)}</b>"
        pay = escape(comment) if comment else "любой"
        body = f"\n{e('swap')} Способ оплаты: <b>{pay}</b>"
    else:
        body = f"\n<blockquote>{chr(10).join(lines)}</blockquote>"
    if status == "open":
        return f"{head}{body}\n{e('clock')} Активно ещё <b>{ttl_min} мин</b>"
    if status == "closed":
        return f"{head}{body}\n{e('check')} <b>Закрыто</b>" + (f" · #{order_id}" if order_id else "")
    if status == "cancelled":
        return f"{head}{body}\n{e('cross')} <i>Отменено покупателем</i>"
    if status == "replaced":
        return f"{head}{body}\n{e('swap')} <i>Заменено новой позицией</i>"
    return f"{head}{body}\n{e('hourglass')} <i>Время вышло</i>"


# ---------- закрытие ордера ----------
def _next_line(nxt, prog, left, kind) -> str:
    if not nxt:
        return ""
    if kind == "order":
        tail = f" · нужен ордер от {fmt(RANKS[0][2], 0)} {CURRENCY}"
    else:
        tail = f" · ещё {money(left)}"
    return f"{e('chart')} {bar(prog)} до <b>{escape(nxt)}</b>{tail}\n"


def order_closed_text(*, buyer, seller, amount: float, st: dict, rank, ref: str) -> str:
    name, nxt, prog, left, kind = rank
    t = (f"{e('coin')} <b>{name_of(buyer)}</b>  <code>+{fmt(amount)}</code>\n"
         f"<blockquote>{e('usdt')} {handle(seller)} — начислено <b>{money(amount)}</b></blockquote>\n"
         f"{e('star')} Статус: <u>{escape(name)}</u>\n"
         f"{e('list')} Закрыто ордеров: <b>{st['b_orders']}</b>\n"
         f"{e('card')} Сумма ордеров: <b>{money(st['b_sum'])}</b>\n")
    t += _next_line(nxt, prog, left, kind)
    t += (f"\n\n{e('photo')} <b>Подтверждение сделки</b>\n"
          "Селлеру: нажмите кнопку ниже и отправьте фото в открывшемся диалоге.")
    return t


def status_text(st: dict, rank) -> str:
    name, nxt, prog, left, kind = rank
    t = (f"{e('star')} <u>ВАШ СТАТУС: {escape(name)}</u>\n"
         f"<blockquote>{e('usdt')} Закрыто всего: <b>{money(st['b_sum'])}</b>\n"
         f"{e('trophy')} Лучший ордер: <b>{money(st['b_max'])}</b>\n")
    if nxt:
        t += (f"{e('crown')} До {escape(nxt)}: " +
              (f"нужен ордер от <b>{fmt(RANKS[0][2], 0)} {CURRENCY}</b></blockquote>" if kind == "order"
               else f"осталось <b>{money(left)}</b></blockquote>"))
    else:
        t += f"{e('crown')} Максимальный статус</blockquote>"
    return t


# ---------- профиль ----------
def awards(st: dict) -> list[str]:
    a = []
    if st["b_orders"] >= 1: a.append("Первый ордер")
    if st["b_orders"] >= 10: a.append("10 ордеров")
    if st["b_sum"] >= 100: a.append(f"Оборот 100 {CURRENCY}")
    if st["b_sum"] >= 1000: a.append(f"Оборот 1 000 {CURRENCY}")
    if st["s_orders"] >= 1: a.append("Первая сделка селлера")
    if st["days"] >= FRAME_DAYS: a.append("Рамка активности")
    return a


def profile_caption(row, st: dict, rank) -> str:
    t = f"{e('shield')} <b>{name_of(row)}</b>\n"
    if row["username"]:
        t += f"@{escape(row['username'])}\n"
    t += f"{e('user')} <i>{escape(rank[0])}</i>\n\n"
    t += (f"<blockquote>{e('list')} Закрыто ордеров  <b>{st['b_orders']}</b>\n"
          f"{e('coin')} Оборот  <b>{money(st['b_sum'])}</b>")
    if st["s_orders"]:
        t += f"\n{e('bolt')} Как селлер  <b>{st['s_orders']}</b> · <b>{money(st['s_sum'])}</b>"
    t += "</blockquote>\n\n<u>Награды</u>\n"
    aw = awards(st)
    t += "\n".join(f"{e('star')} <i>{a}</i>" for a in aw) if aw else "<i>пока пусто</i>"
    if st["days"] >= FRAME_DAYS:
        t += f"\n\n{e('check')} Рамка активности открыта"
    else:
        t += f"\n\n{e('chart')} До рамки  <b>{st['days']}/{FRAME_DAYS}</b> активных дней"
    return t


# ---------- статистика, топ, справка ----------
def stats_text(blocks: list[tuple[str, dict]], open_offers: int) -> str:
    t = f"{e('chart')} <b>Статистика</b>\n\n"
    for title, s in blocks:
        avg = s["turnover"] / s["orders"] if s["orders"] else 0
        t += (f"<b>{title}</b>\n<blockquote>{e('list')} Ордеров: <b>{s['orders']}</b> · "
              f"{e('user')} Покупателей: <b>{s['users']}</b>\n"
              f"{e('coin')} Оборот: <b>{money(s['turnover'])}</b> · ср. чек <b>{money(avg)}</b></blockquote>\n")
    return t + f"\n{e('fire')} Активных «хав» сейчас: <b>{open_offers}</b>"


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


def help_text(ttl_min: int) -> str:
    return (
        f"{e('card')} <b>TWOROG · Команды ордерного чата</b>\n\n"
        "<b>1. Создать позицию</b>\n"
        "<code>хав 4500</code> — сумма до 4 500 ₽\n"
        "<code>хав 3000-3500</code> — диапазон\n"
        "<code>/hav 3-5к qr</code> — вариант через меню команд\n"
        f"Позиция активна {ttl_min} мин. Новый хав заменяет предыдущий; свою позицию можно снять кнопкой на карточке.\n\n"
        "<b>2. Закрыть ордер · только селлеры</b>\n"
        "Ответь на сообщение покупателя или карточку ха́ва: <code>+25.1</code> (USDT) "
        "или <code>+7200/88</code> (сумма ₽ / курс). Одна исходная позиция закрывается один раз.\n\n"
        "<b>3. Профиль и статистика</b>\n"
        "<code>я</code> / <code>профиль @ник</code> / <code>/profile @ник</code> / <code>/me</code> — профиль\n"
        "<code>статус</code> / <code>/status</code> — ранг и прогресс\n"
        "<code>топ</code> / <code>/top</code> — рейтинг покупателей и селлеров\n"
        "<code>стата</code> / <code>/stats</code> — статистика чата\n\n"
        "<b>4. Активные позиции и калькулятор</b>\n"
        "<code>балансы</code> / <code>балики</code> / <code>/offers</code> / <code>/balances</code> — список активных хавов (только селлерам)\n"
        "<code>7200/88</code> — расчёт в группе\n"
        "<code>/calc 7200/88</code> или <code>/calc 25×4</code> — расчёт через команду\n\n"
        "<b>5. Модерация · админы чата</b>\n"
        "<code>/ban @user [2д] причина</code> · <code>/unban @user</code>\n"
        "<code>/mute @user 2ч причина</code> · <code>/unmute @user</code>\n"
        "<code>/modlog</code> — последние 10 действий. Нужны права ограничивать участников; "
        "вместо @ника можно ответить на сообщение или указать ID.\n\n"
        "<b>6. Proof · личный чат с ботом</b>\n"
        "Селлер отправляет фото закрытого ордера с подписью <code>/proof chat_id:order_id</code> "
        "или открывает персональную ссылку из карточки. После проверки покупатель и селлер получают результат.\n\n"
        "<code>/help</code> / <code>/commands</code> — эта справка. Команды владельца бота находятся в <code>/admin</code> в личном чате."
    )
