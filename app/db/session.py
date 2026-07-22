"""
Async SQLAlchemy engine + session factory.

Why async here: FastAPI is an ASGI framework built around `async def`
request handlers. If we used the *sync* SQLAlchemy engine, every DB call
would block the entire event loop thread while waiting on Postgres —
killing the concurrency FastAPI gives us for free. `asyncpg` + SQLAlchemy's
async engine let a single process handle many in-flight requests/agent
calls at once without spawning extra threads/processes.
"""

from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings

settings = get_settings()

# `echo=False` keeps SQL query logs off by default; flip to True locally
# when you want to see exactly what SQL SQLAlchemy is generating.
engine = create_async_engine(settings.database_url, echo=False, future=True)

# `expire_on_commit=False` means objects stay usable after a commit instead
# of SQLAlchemy forcing a re-fetch from the DB the next time you touch an
# attribute — convenient when we return an ORM object straight out of an
# API route after committing it.
AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """
    FastAPI dependency: yields a DB session for the duration of one request,
    and guarantees it's closed afterward (even if the request raised).

    Usage in a route:
        @app.get("/foo")
        async def foo(db: AsyncSession = Depends(get_db)):
            ...
    """
    async with AsyncSessionLocal() as session:
        yield session
