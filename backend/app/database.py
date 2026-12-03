"""SQLAlchemy engine and transaction helpers for the application database."""

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.models import Base


def create_database_engine(url: str) -> Engine:
    """Create an engine with connection safety settings for the selected dialect.

        Args:
            url: SQLAlchemy connection URL for the application database.

        Returns:
            An engine configured with connection health checks.
        """
    # SQLite connections may be used across request threads in this application.
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    engine = create_engine(url, connect_args=connect_args, pool_pre_ping=True)
    if url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def enable_foreign_keys(dbapi_connection, _connection_record) -> None:  # type: ignore[no-untyped-def]
            # SQLite enables foreign-key enforcement separately for each connection.
            """Enable foreign keys.

            Args:
            dbapi_connection: The dbapi connection value.
            _connection_record: The  connection record value.
            """
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return engine


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Build sessions that keep loaded ORM attributes available after commits.

        Args:
            engine: Engine used to create database sessions.

        Returns:
            A session factory bound to ``engine``.
        """
    # Response code can read ORM attributes after its transaction has committed.
    return sessionmaker(engine, expire_on_commit=False)


def initialize_database(engine: Engine) -> None:
    """Create missing ORM tables for a fresh database.

        Args:
            engine: Engine connected to the database to initialize.
        """
    # create_all supports fresh databases; schema changes require Alembic migrations.
    Base.metadata.create_all(engine)


@contextmanager
def session_scope(factory: sessionmaker[Session]) -> Iterator[Session]:
    """Yield a session and own its commit, rollback, and cleanup lifecycle.

        Args:
            factory: Factory used to construct the scoped session.

        Yields:
            An open SQLAlchemy session for one unit of work.
        """
    # The scope owns commit, rollback, and closure even when its caller raises.
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
