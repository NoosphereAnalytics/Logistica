from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from contextlib import contextmanager
from logistica.infrastructure.db.sql.models import Base

from logistica.core import settings


def _create_engine(url: str):
    kwargs: dict[str, object] = {"echo": settings.verbose}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
        # When using an in-memory database we need a StaticPool so all sessions
        # share the same connection (otherwise each session sees a fresh DB).
        if url in {"sqlite://", "sqlite:///:memory:"}:
            kwargs["poolclass"] = StaticPool
    else:
        kwargs["pool_size"] = 20
        kwargs["max_overflow"] = 0
    return create_engine(url, **kwargs)


URL = settings.resolved_database_url()
engine = _create_engine(URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def configure_engine(url: str | None = None) -> None:
    """Reconfigure the global engine/session factory (useful for tests)."""

    global URL, engine, SessionLocal

    target_url = url or settings.resolved_database_url()
    new_engine = _create_engine(target_url)
    new_session_local = sessionmaker(autocommit=False, autoflush=False, bind=new_engine)

    try:
        engine.dispose()
    except Exception:
        pass

    engine = new_engine
    SessionLocal = new_session_local
    URL = target_url


def get_session():
    return SessionLocal()


@contextmanager
def get_session_context():
    """Context manager for general-purpose session management."""
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except:
        session.rollback()
        raise
    finally:
        session.close()


def get_session_generator():
    """Generator for FastAPI dependency injection."""
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
