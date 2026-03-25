"""
Database connection layer.

Provides:
  • engine       – SQLAlchemy engine connected to PostgreSQL
  • Base         – declarative base for ORM models
  • get_db       – FastAPI dependency that yields a scoped session
  • create_tables – bootstrap schema on startup
  • check_connection – liveness probe
"""

import os
import logging
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker, declarative_base

logger = logging.getLogger(__name__)

# ── Configuration ─────────────────────────────────────────────────────────────
DATABASE_URL: str = os.getenv(
    "DATABASE_URL",
    "postgresql://postgres:password@postgres:5432/customer_db",
)

# ── Engine ────────────────────────────────────────────────────────────────────
engine = create_engine(
    DATABASE_URL,
    pool_size=5,
    max_overflow=10,
    pool_pre_ping=True,     # drop stale connections before use
    pool_recycle=300,       # recycle connections every 5 minutes
    echo=False,             # set True to log all SQL statements
)

# ── Session Factory ───────────────────────────────────────────────────────────
SessionLocal = sessionmaker(
    bind=engine,
    autocommit=False,
    autoflush=False,
)

# ── Declarative Base ──────────────────────────────────────────────────────────
Base = declarative_base()


# ── FastAPI Dependency ────────────────────────────────────────────────────────
def get_db():
    """Yield a database session and guarantee it is closed afterwards."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# ── Schema Bootstrap ──────────────────────────────────────────────────────────
def create_tables() -> None:
    """Create all ORM-mapped tables that do not yet exist in the database."""
    from models.customer import Customer  # noqa: F401 – registers model with Base
    Base.metadata.create_all(bind=engine)
    logger.info("Database tables verified / created.")


def check_connection() -> bool:
    """Return True if the database is reachable, False otherwise."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception as exc:  # noqa: BLE001
        logger.error("Database connection failed: %s", exc)
        return False
