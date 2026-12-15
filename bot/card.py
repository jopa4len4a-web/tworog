"""Профильная карточка Twaraga — объёмный графит (вся отрисовка в design.py)."""
from .config import CURRENCY, FRAME_DAYS
from .design import render_profile
from .pictures import render_profile_template
from .utils import fmt


def make_card(*, user_id: int, name: str, username: str | None, rank: str, orders: int, turnover: float,
              best: float, days: int, avatar: bytes | None, next_name: str | None = None,
              progress: float = 0.0) -> bytes:
    data = dict(user_id=user_id, name=name, username=username, rank=rank, orders=orders,
                 turnover=turnover, best=best, days=days, frame_days=FRAME_DAYS, avatar=avatar,
                 next_name=next_name, progress=progress, currency=CURRENCY, fmt=fmt)
    raster = render_profile_template(**data)
    return raster if raster is not None else render_profile(**data)
