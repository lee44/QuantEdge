"""Migration coverage for separating prior position-aware reports."""

import json

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from app.database import create_database_engine
from app.models import Base, ResearchJobRecord, UserRecord
from migrations.versions import d2_portfolio_research_jobs as migration
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session


@pytest.mark.parametrize("precreated", [False, True])
def test_migration_moves_only_position_reports_and_restores_them(monkeypatch, tmp_path, precreated):
    """Preserve old Portfolio reports while Markets reports remain in place.

    Args:
        monkeypatch: Pytest patch fixture.
        tmp_path: Temporary SQLite database directory.
        precreated: Whether application startup already created the new table.
    """
    engine = create_database_engine(f"sqlite:///{tmp_path / 'migration.db'}")
    if precreated:
        Base.metadata.create_all(engine)
    else:
        UserRecord.__table__.create(engine)
        ResearchJobRecord.__table__.create(engine)
    with Session(engine) as session:
        session.add(UserRecord(id="owner", email="owner@example.com", password_hash="unused"))
        session.flush()
        session.add_all([
            ResearchJobRecord(id="markets", user_id="owner", symbol="AAPL", analysis_date="2026-12-04",
                              provider="openai", status="SUCCEEDED", report_json=json.dumps({"verdict": "Buy"})),
            ResearchJobRecord(id="portfolio", user_id="owner", symbol="AAPL", analysis_date="2026-12-04",
                              provider="openai", status="SUCCEEDED",
                              report_json=json.dumps({"verdict": "Hold", "position_context": {"positions": [{"ticker": "AAPL"}]}})),
        ])
        session.commit()
    with engine.begin() as connection:
        monkeypatch.setattr(migration, "op", Operations(MigrationContext.configure(connection)))
        migration.upgrade()
        assert connection.execute(text("SELECT id FROM research_jobs")).scalars().all() == ["markets"]
        assert connection.execute(text("SELECT id FROM portfolio_research_jobs")).scalars().all() == ["portfolio"]
        migration.downgrade()
        assert set(connection.execute(text("SELECT id FROM research_jobs")).scalars()) == {"markets", "portfolio"}
    assert not inspect(engine).has_table("portfolio_research_jobs")
