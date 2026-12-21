from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncIterator
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy import create_engine, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import Session, sessionmaker

from core.config import get_settings
from db.models import Base

settings = get_settings()


def _normalize_async_db_url(url: str) -> str:
    if url.startswith("postgres://"):
        url = "postgresql+asyncpg://" + url[len("postgres://"):]
    elif url.startswith("postgresql://") and "+asyncpg" not in url:
        url = "postgresql+asyncpg://" + url[len("postgresql://"):]

    if url.startswith("postgresql+asyncpg://") and "?" in url:
        parts = urlsplit(url)
        filtered = []
        ssl_val = None
        for k, v in parse_qsl(parts.query, keep_blank_values=True):
            if k == "sslmode":
                ssl_val = "require" if v in {"require", "verify-ca", "verify-full"} else v
            elif k == "channel_binding":
                continue
            else:
                filtered.append((k, v))
        if ssl_val and not any(k == "ssl" for k, _ in filtered):
            filtered.append(("ssl", ssl_val))
        url = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(filtered), parts.fragment))
    return url


def _normalize_sync_db_url(url: str) -> str:
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://"):]
    if url.startswith("postgresql+asyncpg://"):
        return "postgresql+psycopg://" + url[len("postgresql+asyncpg://"):]
    if url.startswith("postgresql://") and "+psycopg" not in url:
        return "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


async_engine = create_async_engine(
    _normalize_async_db_url(settings.DATABASE_URL),
    echo=False,
    future=True,
    pool_pre_ping=True,
)
AsyncSessionLocal = async_sessionmaker(
    bind=async_engine,
    class_=AsyncSession,
    expire_on_commit=False,
)

sync_engine = create_engine(
    _normalize_sync_db_url(settings.DATABASE_SYNC_URL or settings.DATABASE_URL),
    echo=False,
    future=True,
    pool_pre_ping=True,
)
SyncSessionLocal = sessionmaker(
    bind=sync_engine,
    class_=Session,
    expire_on_commit=False,
)


async def init_db() -> None:
    async with async_engine.begin() as conn:
        dialect_name = conn.dialect.name
        if dialect_name == "postgresql":
            await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.run_sync(Base.metadata.create_all)

    # Lightweight column migrations for existing databases; run each in an
    # isolated transaction because any failed DDL statement aborts an active
    # PostgreSQL transaction block.
    if dialect_name == "postgresql":
        alter_stmts = [
            "ALTER TABLE jobs ALTER COLUMN apply_url TYPE TEXT",
            "ALTER TABLE jobs ALTER COLUMN official_pdf_url TYPE TEXT",
            "ALTER TABLE jobs ADD COLUMN IF NOT EXISTS canonical_url TEXT",
            "ALTER TABLE jobs ADD COLUMN IF NOT EXISTS discovery_tier VARCHAR(32) DEFAULT 'curated'",
            "ALTER TABLE email_events ALTER COLUMN action_url TYPE TEXT",
            "ALTER TABLE user_profile ADD COLUMN IF NOT EXISTS user_id VARCHAR(36)",
            "ALTER TABLE applications ADD COLUMN IF NOT EXISTS user_id VARCHAR(36)",
            "ALTER TABLE email_events ADD COLUMN IF NOT EXISTS user_id VARCHAR(36)",
        ]
    else:
        alter_stmts = [
            "ALTER TABLE jobs ADD COLUMN canonical_url TEXT",
            "ALTER TABLE jobs ADD COLUMN discovery_tier VARCHAR(32) DEFAULT 'curated'",
            "ALTER TABLE user_profile ADD COLUMN user_id VARCHAR(36)",
            "ALTER TABLE applications ADD COLUMN user_id VARCHAR(36)",
            "ALTER TABLE email_events ADD COLUMN user_id VARCHAR(36)",
        ]

    for stmt in alter_stmts:
        try:
            async with async_engine.begin() as conn:
                await conn.execute(text(stmt))
        except Exception:
            pass


async def get_db() -> AsyncIterator[AsyncSession]:
    async with AsyncSessionLocal() as session:
        try:
            yield session
        finally:
            await session.close()


@asynccontextmanager
async def session_scope() -> AsyncIterator[AsyncSession]:
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
