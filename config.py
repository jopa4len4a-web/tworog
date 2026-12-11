import os
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN", "PASTE_BOT_TOKEN_HERE")
ADMIN_IDS = {
    int(x.strip()) for x in os.getenv("ADMIN_IDS", "").split(",")
    if x.strip().isdigit()
}
DEFAULT_CHAT_ID = int(os.getenv("CHAT_ID", "0") or 0)
DB_PATH = os.path.join(os.path.dirname(__file__), "bot.db")
STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")
ORDER_TTL_SECONDS = 30 * 60
