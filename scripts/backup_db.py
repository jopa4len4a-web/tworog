"""Consistent SQLite backup with verification and retention."""

import argparse
from contextlib import closing
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


def create_backup(source: Path, keep: int = 14) -> Path:
    source = source.expanduser().resolve()
    if keep < 1:
        raise ValueError("keep must be at least 1")
    if not source.is_file():
        raise FileNotFoundError(f"Database file not found: {source}")

    backup_dir = source.parent / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    target = backup_dir / f"bot-{stamp}.db"
    temporary = backup_dir / f".{target.name}.tmp"

    try:
        # SQLite's backup API reads a consistent snapshot, including committed WAL data.
        with closing(sqlite3.connect(
            f"file:{source.as_posix()}?mode=ro", uri=True, timeout=20
        )) as src:
            with closing(sqlite3.connect(temporary, timeout=20)) as dst:
                src.backup(dst)
                result = dst.execute("PRAGMA quick_check").fetchone()
                if not result or result[0] != "ok":
                    raise RuntimeError(f"Backup integrity check failed: {result}")

        temporary.replace(target)
    finally:
        if temporary.exists():
            temporary.unlink()

    # UTC timestamp (including microseconds) is embedded in the filename;
    # use it for stable ordering even on filesystems with coarse mtime precision.
    copies = sorted(backup_dir.glob("bot-*.db"), key=lambda path: path.name, reverse=True)
    for old in copies[keep:]:
        old.unlink()

    return target


def main() -> None:
    parser = argparse.ArgumentParser(description="Create and verify a SQLite backup.")
    parser.add_argument(
        "database",
        nargs="?",
        default=os.getenv("DB_PATH", "data/bot.db"),
        help="SQLite database path (defaults to DB_PATH or data/bot.db)",
    )
    parser.add_argument("--keep", type=int, default=14, help="Number of backups to retain")
    args = parser.parse_args()

    backup = create_backup(Path(args.database), keep=args.keep)
    print(f"Backup created and verified: {backup}")


if __name__ == "__main__":
    main()
