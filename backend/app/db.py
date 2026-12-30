from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings

_engine: Engine | None = None


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        # pre_ping replaces connections that a database restart has closed.
        _engine = create_engine(get_settings().database_url, pool_pre_ping=True)
    return _engine


def get_db() -> Iterator[Session]:
    maker = sessionmaker(bind=get_engine(), expire_on_commit=False)
    session = maker()
    try:
        yield session
    finally:
        session.close()
