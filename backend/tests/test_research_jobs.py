"""Research job lifecycle without external model or data calls."""

import asyncio
from importlib import import_module
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest
from app.api.router import TradingAgentsRequest, get_tradingagents_report, list_tradingagents_reports, tradingagents_report
from app.database import create_database_engine, create_session_factory
from app.models import Base, PortfolioResearchJobRecord, ResearchJobRecord, UserRecord
from app.services.auth import AuthenticatedUser
from app.services import research_jobs
from app.domain import Account, Position
from fastapi import BackgroundTasks, HTTPException
from sqlalchemy import select


@pytest.fixture
def job_context(tmp_path):
    """Create a temporary database and two distinct account identities.

    Args:
        tmp_path: Pytest temporary directory fixture.

    Returns:
        Session factory and authenticated users.
    """
    engine = create_database_engine(f"sqlite:///{tmp_path / 'research.db'}")
    Base.metadata.create_all(engine)
    factory = create_session_factory(engine)
    with factory.begin() as session:
        session.add_all([
            UserRecord(id="user-1", email="one@example.com", password_hash="unused"),
            UserRecord(id="user-2", email="two@example.com", password_hash="unused"),
        ])
    return factory, AuthenticatedUser("user-1", "one@example.com", "ADMIN"), AuthenticatedUser("user-2", "two@example.com", "ADMIN")


def test_submission_returns_before_research_and_restores_result(monkeypatch, job_context):
    """Persist queued work, then retrieve its completed result by owner.

    Args:
        monkeypatch: Pytest patch fixture.
        job_context: Temporary database and users.
    """
    factory, owner, other = job_context
    settings = SimpleNamespace(openai_api_key=None, tauric_api_key=None,
                               tradingagents_openai_model="openai/gpt-4.1",
                               tradingagents_ollama_model=None,
                               tradingagents_ollama_base_url="http://localhost:11434/v1",
                               tradingagents_lm_studio_model="google/gemma-4-e4b",
                               tradingagents_lm_studio_base_url="http://localhost:1234/v1")
    credentials = SimpleNamespace(get=lambda _user_id, _name: None)
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(session_factory=factory, settings=settings, credentials=credentials)))
    tasks = BackgroundTasks()
    payload = TradingAgentsRequest(symbol="aapl", provider="lm_studio", analysis_date=date(2026, 12, 4))
    queued = asyncio.run(tradingagents_report(payload, request, tasks, owner, None))
    assert queued["status"] == "QUEUED"
    assert queued["created_at"].endswith("+00:00")
    assert len(tasks.tasks) == 1

    monkeypatch.setattr(research_jobs, "run_research", lambda *_args: {"symbol": "AAPL", "sections": {"Decision": "Hold"}})
    research_jobs.execute_job(factory, queued["id"], tasks.tasks[0].args[2])
    saved = asyncio.run(get_tradingagents_report(queued["id"], request, owner))
    assert saved["status"] == "SUCCEEDED"
    assert saved["report"]["sections"] == {"Decision": "Hold"}
    assert len(asyncio.run(list_tradingagents_reports(request, "AAPL", owner))) == 1
    assert asyncio.run(list_tradingagents_reports(request, "AAPL", other)) == []
    with pytest.raises(HTTPException) as exc:
        asyncio.run(get_tradingagents_report(queued["id"], request, other))
    assert exc.value.status_code == 404


def test_duplicate_active_job_and_sanitized_failure(monkeypatch, job_context):
    """Avoid duplicate model calls and store a safe failure message.

    Args:
        monkeypatch: Pytest patch fixture.
        job_context: Temporary database and users.
    """
    factory, owner, _other = job_context
    first, created = research_jobs.create_job(factory, owner.id, "AAPL", date(2026, 12, 4), "lm_studio")
    second, created_again = research_jobs.create_job(factory, owner.id, "AAPL", date(2026, 12, 4), "lm_studio")
    assert created and not created_again and first.id == second.id

    def fail_research(*_args):
        """Raise a provider error that should not reach the API.

        Args:
            *_args: Unused research arguments.
        """
        raise RuntimeError("secret diagnostic")

    monkeypatch.setattr(research_jobs, "run_research", fail_research)
    research_jobs.execute_job(factory, first.id, ())
    with factory() as session:
        record = session.scalar(select(ResearchJobRecord).where(ResearchJobRecord.id == first.id))
        assert record.status == "FAILED"
        assert "secret diagnostic" not in (record.error or "")


@pytest.mark.parametrize(("provider", "model_index", "expected_model"),
                         [("ollama", 7, "qwen3:8b"),
                          ("lm_studio", 9, "google/gemma-4-e4b")])
def test_local_provider_uses_its_own_saved_model(job_context, provider, model_index, expected_model):
    """Keep the two local model IDs separate when queuing research.

    Args:
        job_context: Temporary database and authenticated users.
        provider: Selected local research provider.
        model_index: Provider model position in the worker arguments.
        expected_model: Saved model ID for that provider.
    """
    factory, owner, _other = job_context
    values = {"ollama_model": "qwen3:8b", "lm_studio_model": "google/gemma-4-e4b",
              "local_llm_host": "http://192.168.1.111:11434/v1"}
    credentials = SimpleNamespace(get=lambda _user_id, name: values.get(name))
    settings = SimpleNamespace(tradingagents_openai_model="openai/gpt-4.1",
                               tradingagents_ollama_model=None,
                               tradingagents_ollama_base_url="http://localhost:11434/v1",
                               tradingagents_lm_studio_model=None,
                               tradingagents_lm_studio_base_url="http://localhost:1234/v1")
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
        session_factory=factory, settings=settings, credentials=credentials)))
    tasks = BackgroundTasks()
    payload = TradingAgentsRequest(symbol="aapl", provider=provider, analysis_date=date(2026, 12, 4))

    asyncio.run(tradingagents_report(payload, request, tasks, owner, None))

    arguments = tasks.tasks[0].args[2]
    assert arguments[model_index] == expected_model
    assert arguments[8] == "http://192.168.1.111:11434/v1"
    assert arguments[10] == "http://localhost:1234/v1"


def test_saved_research_provider_controls_job_and_worker(job_context):
    """Ignore a stale request provider after a user saves a Settings choice.

    Args:
        job_context: Temporary database and authenticated users.
    """
    factory, owner, _other = job_context
    values = {"research_provider": "lm_studio", "lm_studio_model": "google/gemma-4-e4b"}
    credentials = SimpleNamespace(get=lambda _user_id, name: values.get(name))
    settings = SimpleNamespace(tradingagents_openai_model="openai/gpt-4.1",
                               tradingagents_ollama_model=None,
                               tradingagents_ollama_base_url="http://localhost:11434/v1",
                               tradingagents_lm_studio_model=None,
                               tradingagents_lm_studio_base_url="http://localhost:1234/v1")
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
        session_factory=factory, settings=settings, credentials=credentials)))
    tasks = BackgroundTasks()
    payload = TradingAgentsRequest(symbol="aapl", provider="ollama", analysis_date=date(2026, 12, 4))

    queued = asyncio.run(tradingagents_report(payload, request, tasks, owner, None))

    assert queued["provider"] == "lm_studio"
    assert tasks.tasks[0].args[2][2] == "lm_studio"
    assert tasks.tasks[0].args[2][9] == "google/gemma-4-e4b"


def test_default_research_date_uses_host_day_and_rejects_future(monkeypatch):
    """Avoid a UTC next-day request before TradingAgents reaches that date.

    Args:
        monkeypatch: Pytest patch fixture.
    """
    router_module = import_module("app.api.router")

    class LocalDate(date):
        """Represent the host still being on December 8 after UTC midnight."""

        @classmethod
        def today(cls):
            """Return the current local day.

            Returns:
                Fixed host date for the boundary test.
            """
            return cls(2026, 12, 8)

    monkeypatch.setattr(router_module, "date", LocalDate)
    payload = TradingAgentsRequest(symbol="NVDA", provider="lm_studio")
    assert payload.analysis_date == date(2026, 12, 8)
    future = TradingAgentsRequest(symbol="NVDA", provider="lm_studio", analysis_date=date(2026, 12, 9))
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(settings=SimpleNamespace())))
    user = AuthenticatedUser("user-1", "one@example.com", "ADMIN")
    with pytest.raises(HTTPException) as exc:
        asyncio.run(tradingagents_report(future, request, BackgroundTasks(), user, None))
    assert exc.value.status_code == 422


def test_portfolio_research_uses_authenticated_account_position(job_context):
    """Build the TradingAgents context from server state instead of browser amounts.

    Args:
        job_context: Temporary database and account owner.
    """
    factory, owner, _other = job_context
    position = Position("AAPL", Decimal("2"), Decimal("100"))
    account = Account(cash=Decimal("500"), positions={"AAPL": position})
    settings = SimpleNamespace(openai_api_key=None, tauric_api_key=None,
                               tradingagents_openai_model="openai/gpt-4.1",
                               tradingagents_ollama_model=None,
                               tradingagents_ollama_base_url="http://localhost:11434/v1",
                               tradingagents_lm_studio_model="local/model",
                               tradingagents_lm_studio_base_url="http://localhost:1234/v1")
    trading = SimpleNamespace(account=lambda _user_id: account, environment="SIMULATION")
    state = SimpleNamespace(session_factory=factory, settings=settings,
                            credentials=SimpleNamespace(get=lambda _user_id, _name: None),
                            trading_for=lambda _user_id: trading,
                            market_data=SimpleNamespace(get_quote=lambda _symbol: SimpleNamespace(last=Decimal("110"), source="SIMULATED")))
    request = SimpleNamespace(app=SimpleNamespace(state=state))
    tasks = BackgroundTasks()
    payload = TradingAgentsRequest(symbol="aapl", provider="lm_studio", analysis_date=date(2026, 12, 4), include_position=True)
    queued = asyncio.run(tradingagents_report(payload, request, tasks, owner, None))
    snapshot = tasks.tasks[0].args[2][-1]
    assert snapshot["positions"] == [{"ticker": "AAPL", "quantity": "2", "average_price": "100"}]
    assert snapshot["unrealized_pl"] == "20.00"
    assert snapshot["quote_source"] == "SIMULATED"
    assert queued["scope"] == "portfolio"
    with factory() as session:
        assert session.get(PortfolioResearchJobRecord, queued["id"]) is not None
        assert session.get(ResearchJobRecord, queued["id"]) is None


def test_portfolio_and_markets_research_histories_are_separate(job_context):
    """Keep report lists and detail lookups scoped to their source page.

    Args:
        job_context: Temporary research database and users.
    """
    factory, owner, other = job_context
    markets, _ = research_jobs.create_job(factory, owner.id, "AAPL", date(2026, 12, 4), "lm_studio")
    portfolio, _ = research_jobs.create_job(factory, owner.id, "AAPL", date(2026, 12, 4),
                                            "lm_studio", PortfolioResearchJobRecord)
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(session_factory=factory)))
    market_list = asyncio.run(list_tradingagents_reports(request, "AAPL", owner))
    portfolio_list = asyncio.run(list_tradingagents_reports(request, "AAPL", owner, True))
    assert [item["id"] for item in market_list] == [markets.id]
    assert [item["id"] for item in portfolio_list] == [portfolio.id]
    assert market_list[0]["scope"] == "markets"
    assert portfolio_list[0]["scope"] == "portfolio"
    assert asyncio.run(get_tradingagents_report(portfolio.id, request, owner, True))["id"] == portfolio.id
    with pytest.raises(HTTPException) as wrong_scope:
        asyncio.run(get_tradingagents_report(markets.id, request, owner, True))
    assert wrong_scope.value.status_code == 404
    with pytest.raises(HTTPException) as wrong_user:
        asyncio.run(get_tradingagents_report(portfolio.id, request, other, True))
    assert wrong_user.value.status_code == 404
