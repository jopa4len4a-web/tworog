"""Карточки TWOROG: процедурный рендер 1800×560 (см. plate.py).

PNG из pictures/ больше не используются — это лишь визуальный ориентир стиля.
Выбор типа карточки по заголовку остаётся прежним; при любой ошибке возвращается None,
и vector.py откатывается на старый рендер из design.py.
"""
from __future__ import annotations

import html
import re
from html.parser import HTMLParser

from . import plate

TEMPLATES = {name: name for name in plate.TEMPLATES}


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
        (("успеш", "сделка завершена", "закрыто ордеров", "начислено"), "success"),
        (("статистика", "топ покупателей", "топ селлеров", "оборот чата"), "stats"),
        (("уведомлен", "оповещен"), "notification"),
        (("загрузка", "подождите"), "loading"),
        (("пока пусто", "нет открытых", "список пуст"), "empty"),
    )
    for needles, name in rules:
        if any(needle in value for needle in needles):
            return name
    return "header"


def template_exists(name: str) -> bool:
    return name in plate.TEMPLATES


def render_picture_card(template: str, title: str, body: str = "") -> bytes | None:
    try:
        heading = plain_text(title).replace("\n", " ") or "TWOROG"
        return plate.render_card(template if template in plate.TEMPLATES else "header", heading)
    except Exception:
        return None


def render_profile_template(**data) -> bytes | None:
    try:
        return plate.render_profile(**data)
    except Exception:
        return None
