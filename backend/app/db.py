"""Database engine and session management for SQLModel (PostgreSQL / SQLite)."""

from collections.abc import Generator
from pathlib import Path
from sqlmodel import Session, SQLModel, create_engine
from app.config import get_settings


def _build_engine():
    settings = get_settings()
    db_url = settings.normalized_database_url
    connect_args = {}
    if db_url.startswith("sqlite"):
        db_file = db_url.replace("sqlite:///", "", 1)
        if db_file and db_file != ":memory:":
            Path(db_file).parent.mkdir(parents=True, exist_ok=True)
        connect_args = {"check_same_thread": False}
    return create_engine(db_url, echo=False, connect_args=connect_args, pool_pre_ping=True)


engine = _build_engine()


def init_db() -> None:
    """Create all SQLModel tables if they do not exist."""
    SQLModel.metadata.create_all(engine)


def get_session() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped SQLModel session."""
    with Session(engine) as session:
        yield session
