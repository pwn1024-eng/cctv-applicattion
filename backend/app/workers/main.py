"""Standalone worker process: python -m app.workers.main"""
import asyncio

from app.core.db import init_db
from app.core.logging import setup_logging
from app.workers import recorder
from app.workers.health_monitor import run_forever


async def main() -> None:
    setup_logging()
    await init_db()
    await asyncio.gather(run_forever(), recorder.run_forever())


if __name__ == "__main__":
    asyncio.run(main())
