# TWOROG raster card assets

All card artwork in this folder is stored as PNG. The profile artwork is a dynamic 1080×1350 (4:5) background: the bot inserts the avatar, two-line display name, username, rank, metrics, progress and active-day markers into the reserved zones.

The remaining files are finished compositions. Their large titles, labels, symbols and decorative elements are already part of the PNG, so the renderer must not paint a second title over them. Dynamic details and long text stay in Telegram's caption/message.

| File | Purpose |
|---|---|
| `header.png` | Blank 1080×560 heading plate; the bot adds one fitted title |
| `profile_card.png` | Dynamic member profile, 1080×1350 |
| `order_card.png` | Order-themed artwork; data stays in Telegram text |
| `success_card.png` | Finished success artwork |
| `error_card.png` | Finished error artwork |
| `empty_state.png` | Finished empty-state artwork |
| `rank_up_card.png` | Finished rank-up artwork |
| `loading_card.png` | Finished loading artwork |
| `achievements.png` | Finished achievements artwork |
| `notification_card.png` | Finished notification artwork |
| `gift_card.png` | Finished gift artwork |
| `giveaway_card.png` | Finished giveaway artwork |
| `stats_card.png` | Finished statistics artwork |

Do not add runtime text to a finished composition unless the image is intentionally redesigned with a documented empty text area.
