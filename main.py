"""Точка входа: `python main.py` (то же самое, что `python -m bot`)."""
import asyncio

from bot.__main__ import main

if __name__ == "__main__":
    asyncio.run(main())
