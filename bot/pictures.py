"""Карточки TWARAGA: плоские стикерные карточки (flat.py), приветствие профиля — flat.render_profile.

PNG из pictures/ не используются. На картинке только визуал (бренд, метка, заголовок, иллюстрация);
весь остальной текст идёт подписью к этой же карточке в одном сообщении.
При любой ошибке рендера возвращается None — вызывающий код отправит текст без картинки.
"""
from __future__ import annotations

import html
import re
from html.parser import HTMLParser

from . import flat

TEMPLATES = {name: name for name in flat.TEMPLATES}


class _TextOnly(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts: list[str] = []

    def handle_data(self, data: str):
        self.parts.append(data)

    def handle_starttag(self, tag: str, attrs):
        if tag in {"br", "p", "li", "blockquote"}:
            self.parts.append("\n")

    def handle_endtag(self, tag: str):
        if tag in {"p", "li", "blockquote"}:
            self.parts.append("\n")


def plain_text(value: str) -> str:
    parser = _TextOnly()
    parser.feed(value or "")
    text = html.unescape("".join(parser.parts))
    text = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200d]+", " ", text)
    lines = [" ".join(line.split()) for line in text.replace("\r", "").split("\n")]
    return "\n".join(line for line in lines if line).strip()


def choose_template(title: str, body: str = "") -> str:
    # Тип выбирается только по заголовку: слова из тела путали справку с ордерами.
    value = plain_text(title).casefold()
    rules = (
        (("розыгрыш", "победител", "участник розыгрыша"), "giveaway"),
        (("подарок", "gift"), "gift"),
        (("достижен", "награда", "ачив"), "achievements"),
        (("повышение ранга", "новый ранг", "ранг повышен"), "rank_up"),
        (("ошибка", "не удалось", "отклон", "не найден", "ошибоч"), "error"),
        (("закрыть ордер", "закрытие ордера"), "close"),
        (("успеш", "сделка завершена", "закрыто ордеров", "начислено"), "success"),
        (("рейтинг", "топ покупателей", "топ селлеров"), "top"),
        (("статистика", "оборот чата"), "stats"),
        (("мой ранг", "ваш статус", "статус", "ранг"), "rank"),
        (("новая позиция", "новый хав"), "new_offer"),
        (("активные позиции", "мои позиции", "позиции"), "offers"),
        (("калькулятор", "/calc", "×"), "calc"),
        (("модерация", "журнал действий"), "moderation"),
        (("правила",), "rules"),
        (("команды", "справка", "помощь"), "commands"),
        (("уведомлен", "оповещен"), "notification"),
        (("загрузка", "подождите"), "loading"),
        (("пока пусто", "нет открытых", "список пуст"), "empty"),
    )
    for needles, name in rules:
        if any(needle in value for needle in needles):
            return name
    return "header"


def template_exists(name: str) -> bool:
    return name in flat.TEMPLATES


def render_picture_card(template: str, title: str, body: str = "") -> bytes | None:
    try:
        heading = plain_text(title).replace("\n", " ") or "TWARAGA"
        return flat.render_card(template if template in flat.TEMPLATES else "header", heading)
    except Exception:
        return None


def render_profile_template(**data) -> bytes | None:
    try:
        return flat.render_profile(**data)
    except Exception:
        return None
