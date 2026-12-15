# TWOROG raster card assets

PNG artwork is composed in two ways:

- **Dynamic title backgrounds:** `header.png`, `stats_card.png`, `achievements.png`, `notification_card.png`, `gift_card.png`, and `giveaway_card.png`. Each has its own documented title position in `bot/pictures.py`; the renderer adds exactly one fitted title. The rest of the message stays in Telegram.
- **Finished compositions:** `success_card.png`, `error_card.png`, `empty_state.png`, `rank_up_card.png`, and `loading_card.png`. Their large lettering and decorative elements are already baked into the PNG; do not draw another title over them.
- **Structured artwork:** `profile_card.png` is a dynamic 1080×1350 (4:5) member profile with reserved zones for avatar, stacked name, username, rank, metric labels and values, progress, activity and member ID. `order_card.png` has fixed labels and empty fields; it is intentionally not selected by the current generic message renderer until order data can be placed in each field correctly.

All changing values and long text remain in Telegram's caption/message unless the image has a dedicated, tested layout for them. When changing artwork, update the corresponding renderer layout and regression test together.
