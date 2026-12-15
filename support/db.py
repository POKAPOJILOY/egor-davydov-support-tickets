from __future__ import annotations

from collections.abc import Generator

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from .config import get_settings
from .models import Base

settings = get_settings()
engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,
    pool_size=10,
    max_overflow=20,
    echo=settings.echo_sql,
    connect_args={"options": f"-csearch_path={settings.database_schema}"},
)
SessionLocal = sessionmaker(bind=engine, class_=Session, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def ensure_schema() -> None:
    with engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA IF NOT EXISTS {settings.database_schema}'))
        connection.execute(text(f'SET search_path TO {settings.database_schema}'))


def initialize_database() -> None:
    ensure_schema()
    Base.metadata.create_all(engine)
    if settings.optimized_indexes:
        with engine.begin() as connection:
            connection.execute(text("""
                CREATE INDEX IF NOT EXISTS ix_tickets_created_id
                ON tickets (created_at DESC, id DESC)
            """))
            connection.execute(text("""
                CREATE INDEX IF NOT EXISTS ix_tickets_status_created
                ON tickets (status, created_at DESC, id DESC)
            """))
