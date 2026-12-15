"""
Async database setup (SQLAlchemy 2.x).

Three things live here:
  1. `engine`        - the connection pool to the database (async).
  2. `AsyncSessionLocal` - a factory that hands out database sessions.
  3. `get_db`        - a FastAPI dependency that gives each request its own
                       session and guarantees it is closed afterwards.

Why async? FastAPI is an async framework. When one request is waiting on the
database, the event loop is free to serve other requests instead of blocking.
To get that benefit, every layer that touches the DB must be async too, which
is why the engine, sessions, repositories and services are all `async`.
"""

from collections.abc import AsyncGenerator

from sqlalchemy import MetaData
from sqlalchemy.ext.asyncio import (
    AsyncSession, 
    async_sessionmaker, 
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from src.core.config import settings

# Predictable constraint names so Alembic can create, drop and rename them
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def _normalize_database_url(database_url: str) -> str:
    if database_url.startswith("postgres://"):
        return database_url.replace("postgres://", "postgresql+psycopg://", 1)
    if database_url.startswith("postgresql://"):
        return database_url.replace("postgresql://", "postgresql+psycopg://", 1)
    return database_url


database_url = _normalize_database_url(settings.database_url)

async_engine = create_async_engine(database_url, echo=False,future=True)

asyncSessionLocal = async_sessionmaker(
    bind=async_engine, 
    class_=AsyncSession, 
    expire_on_commit=False,
    autoflush=False,
    autocommit=False,
    )


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """
    FastAPI dependency that yields a database session.

    Usage in a router:
        async def endpoint(db: AsyncSession = Depends(get_db)):
            ...

    The `async with` block guarantees the session is closed (and rolled back
    on error) once the request finishes, so connections are never leaked.
    """
    print("Connecting to the database...")
    async with asyncSessionLocal() as session:
        try:
            yield session
        finally:
            print("Disconnecting from the database...")