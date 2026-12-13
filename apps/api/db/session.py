from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncIterator

from sqlalchemy import create_engine, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import Session, sessionmaker

from core.config import get_settings
from db.models import Base

settings = get_settings()


def _normalize_async_db_url(url: str) -> str:
    if url.startswith("postgres://"):
        return "postgresql+asyncpg://" + url[len("postgres://"):]
    if url.startswith("postgresql://") and "+asyncpg" not in url:
        return "postgresql+asyncpg://" + url[len("postgresql://"):]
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
        if conn.dialect.name == "postgresql":
            await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.run_sync(Base.metadata.create_all)
        # Lightweight column migration for existing databases
        if conn.dialect.name == "postgresql":
            for stmt in [
                "ALTER TABLE jobs ALTER COLUMN apply_url TYPE TEXT",
                "ALTER TABLE jobs ALTER COLUMN official_pdf_url TYPE TEXT",
                "ALTER TABLE email_events ALTER COLUMN action_url TYPE TEXT",
            ]:
                try:
                    await conn.execute(text(stmt))
                except Exception:
                    pass
        for stmt in [
            "ALTER TABLE user_profile ADD COLUMN user_id VARCHAR(36)",
            "ALTER TABLE applications ADD COLUMN user_id VARCHAR(36)",
            "ALTER TABLE email_events ADD COLUMN user_id VARCHAR(36)",
        ]:
            try:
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
