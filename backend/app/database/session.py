import logging
from collections.abc import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings

logger = logging.getLogger(__name__)
engine = create_engine(get_settings().database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


@event.listens_for(engine, "connect")
def _register_vector(dbapi_conn, _record):
    try:
        from pgvector.psycopg import register_vector
        register_vector(dbapi_conn)
    except Exception:  # extension not created yet (before the first migration)
        logger.warning("pgvector type not registered on this connection")


def get_db() -> Iterator[Session]:
    with SessionLocal() as db:
        yield db