"""Periodic SQLite snapshots for the Docker deployment."""

import logging
import os
import time
from pathlib import Path

try:
    from .backup_db import create_backup
except ImportError:  # direct execution: python scripts/backup_loop.py
    from backup_db import create_backup

logging.basicConfig(
    level=os.getenv("BACKUP_LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger("backup")


def main() -> None:
    database = Path(os.getenv("DB_PATH", "/app/data/bot.db"))
    keep = max(1, int(os.getenv("BACKUP_KEEP", "14")))
    interval = max(300, int(os.getenv("BACKUP_INTERVAL_SECONDS", "86400")))

    log.info("Automatic database backup enabled: every %s seconds; keep=%s", interval, keep)
    while True:
        if not database.is_file():
            log.info("Database not created yet: %s", database)
            time.sleep(30)
            continue

        try:
            target = create_backup(database, keep=keep)
            log.info("Verified SQLite backup created: %s", target)
            time.sleep(interval)
        except Exception:
            log.exception("Database backup failed; retrying in 5 minutes")
            time.sleep(300)


if __name__ == "__main__":
    main()
