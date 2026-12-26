from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import NullPool

from app.core.config import get_settings

_url = get_settings().effective_database_url
_kwargs = {"poolclass": NullPool} if _url.startswith("sqlite") else {"pool_pre_ping": True}
engine = create_async_engine(_url, **_kwargs)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def new_id() -> str:
    return str(uuid.uuid4())


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def as_utc(dt: datetime | None) -> datetime | None:
    """SQLite returns naive datetimes; normalise before comparing."""
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


async def get_db():
    async with SessionLocal() as session:
        yield session


async def init_db() -> None:
    # Import models so they are registered on Base.metadata.
    from app.audit import models as _a  # noqa: F401
    from app.auth import models as _b  # noqa: F401
    from app.connections import models as _c  # noqa: F401
    from app.devices import models as _d  # noqa: F401
    from app.recording import models as _r  # noqa: F401

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.run_sync(_add_missing_columns)


def _add_missing_columns(conn) -> None:
    """create_all only creates missing tables. Nullable columns added to a model later are added to the existing
    table here (ALTER TABLE ... ADD COLUMN, no default, no constraint), so existing rows and data are kept as they are."""
    from sqlalchemy import inspect, text

    inspector = inspect(conn)
    for table in Base.metadata.sorted_tables:
        if not inspector.has_table(table.name):
            continue
        present = {c["name"] for c in inspector.get_columns(table.name)}
        for col in table.columns:
            if col.name in present or not col.nullable or col.primary_key:
                continue
            ddl = col.type.compile(dialect=conn.dialect)
            conn.execute(text(f'ALTER TABLE "{table.name}" ADD COLUMN "{col.name}" {ddl}'))
