"""Tests for isolated TradingAgents research without provider calls."""

import json
import subprocess
from datetime import date
from pathlib import Path

import pytest
from app.services import tradingagents_research as research
from app.services import tradingagents_worker as worker


def test_research_uses_project_venv_when_server_python_lacks_package(monkeypatch):
    """Keep VS Code global-Python startup compatible with the research venv.

    Args:
        monkeypatch: Pytest patch fixture.
    """
    monkeypatch.setattr(research.importlib.util, "find_spec", lambda _name: None)
    selected = Path(research._research_python())
    assert selected.is_file()
    assert selected.parent.parent.name == ".venv"


def test_openai_graph_process_and_user_isolation(monkeypatch, tmp_path):
    """Keep provider secrets out of arguments and isolate user state.

    Args:
        monkeypatch: Pytest patch fixture.
        tmp_path: Pytest temporary directory fixture.
    """
    calls = []

    def fake_run(command, **kwargs):
        """Write a fake worker result.

        Args:
            command: Worker argument list.
            **kwargs: Process options and environment.

        Returns:
            Successful fake process result.
        """
        calls.append((command, kwargs))
        research.Path(command[-1]).write_text(json.dumps({"sections": {"Market": "Source dated report"}, "signal": "Hold"}))
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(research.Path, "home", lambda: tmp_path)
    monkeypatch.setattr(research.subprocess, "run", fake_run)
    first = research.run_research("AAPL", date(2026, 12, 4), "openai", "user-1", "test-key", None, "openai/gpt-4.1")
    research.run_research("MSFT", date(2026, 12, 4), "openai", "user-2", "test-key", None, "openai/gpt-4.1")
    assert first["sections"] == {"Market": "Source dated report"}
    assert first["verdict"] == "Hold"
    assert calls[0][0][1:3] == ["-m", "app.services.tradingagents_worker"]
    assert "test-key" not in str(calls[0][0])
    assert calls[0][1]["env"]["OPENAI_API_KEY"] == "test-key"
    assert calls[0][1]["env"]["TRADINGAGENTS_CACHE_DIR"] != calls[1][1]["env"]["TRADINGAGENTS_CACHE_DIR"]
    assert not research.Path(calls[0][0][-1]).exists()


def test_position_snapshot_reaches_worker_without_remaining_on_disk(monkeypatch, tmp_path):
    """Pass the server snapshot to the isolated graph and retain report provenance.

    Args:
        monkeypatch: Pytest patch fixture.
        tmp_path: Private temporary home directory.
    """
    snapshot = {"positions": [{"ticker": "AAPL", "quantity": "3", "average_price": "100"}],
                "cash": "500", "currency": "USD", "unrealized_pl": "12.00"}
    seen = {}

    def fake_run(command, **_kwargs):
        """Capture the private snapshot and write a deterministic result.

        Args:
            command: Child process arguments.
            **_kwargs: Unused process settings.

        Returns:
            Successful process status.
        """
        seen["context"] = json.loads(Path(command[-1]).read_text(encoding="utf-8"))
        seen["path"] = command[-1]
        Path(command[-2]).write_text(json.dumps({"sections": {"Decision": "Hold"}, "signal": "Hold"}))
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(research.Path, "home", lambda: tmp_path)
    monkeypatch.setattr(research.subprocess, "run", fake_run)
    report = research.run_research("AAPL", date(2026, 12, 4), "openai", "user", "test-key", None,
                                   "openai/gpt-4.1", position_context=snapshot)
    assert seen["context"] == snapshot
    assert report["position_context"] == snapshot
    assert not Path(seen["path"]).exists()


def test_unsupported_provider_fails_before_start():
    """Reject Tauric before starting an unsupported provider."""
    with pytest.raises(research.ResearchUnavailable, match="does not support Tauric"):
        research.run_research("AAPL", date(2026, 12, 4), "tauric", "user", None, "test", "openai/gpt-4.1")


@pytest.mark.parametrize(
    ("provider", "model", "endpoint"),
    [("ollama", "qwen3:8b", "http://localhost:11434/v1"),
     ("lm_studio", "local/model", "http://localhost:1234/v1")],
)
def test_local_provider_uses_configured_model_without_openai_key(monkeypatch, tmp_path, provider, model, endpoint):
    """Route local providers without a paid key or browser-supplied endpoint.

    Args:
        monkeypatch: Pytest patch fixture.
        tmp_path: Pytest temporary directory fixture.
        provider: Local provider choice.
        model: Backend model identifier.
        endpoint: Backend endpoint URL.
    """
    def fake_run(command, **kwargs):
        """Capture the isolated child invocation.

        Args:
            command: Child process arguments.
            **kwargs: Process options and environment.

        Returns:
            Successful fake process result.
        """
        assert command[5] == provider
        assert command[6] == model
        assert kwargs["env"]["TRADINGAGENTS_LOCAL_BASE_URL"] == endpoint
        assert kwargs["env"]["OPENAI_API_KEY"] == ""
        Path(command[-1]).write_text(json.dumps({"sections": {"Market": "Local report"}, "signal": "Buy"}))
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(research.Path, "home", lambda: tmp_path)
    monkeypatch.setattr(research.subprocess, "run", fake_run)
    report = research.run_research("AAPL", date(2026, 12, 4), provider, "user", None, None,
                                   "openai/gpt-4.1", model if provider == "ollama" else None,
                                   endpoint if provider == "ollama" else "http://localhost:11434/v1",
                                   model if provider == "lm_studio" else None,
                                   endpoint if provider == "lm_studio" else "http://localhost:1234/v1")
    assert report["model"] == model
    assert report["verdict"] == "Buy"


def test_local_provider_needs_model_before_process():
    """Return an actionable configuration error for an unset local model."""
    with pytest.raises(research.ResearchUnavailable, match="ollama research model is not configured"):
        research.run_research("AAPL", date(2026, 12, 4), "ollama", "user", None, None, "openai/gpt-4.1")


def test_unwritable_research_home_returns_actionable_error(monkeypatch, tmp_path):
    """Report storage permission failures without exposing filesystem paths.

    Args:
        monkeypatch: Pytest patch fixture.
        tmp_path: Temporary home directory.
    """
    monkeypatch.setattr(research.Path, "home", lambda: tmp_path)
    original_mkdir = research.Path.mkdir

    def deny_research_storage(path, *args, **kwargs):
        """Simulate a container home owned by another user.

        Args:
            path: Directory being created.
            *args: Positional mkdir arguments.
            **kwargs: Keyword mkdir arguments.

        Returns:
            None when a non-research directory is created.
        """
        if ".quantedge" in path.parts:
            raise PermissionError("private path")
        return original_mkdir(path, *args, **kwargs)

    monkeypatch.setattr(research.Path, "mkdir", deny_research_storage)
    with pytest.raises(research.ResearchUnavailable, match="research storage is not writable") as error:
        research.run_research("NVDA", date(2026, 12, 15), "ollama", "user", None, None,
                              "openai/gpt-4.1", "qwen3:8b")
    assert "private path" not in str(error.value)


def test_local_provider_rejects_endpoint_credentials():
    """Keep URL credentials out of child arguments and error responses."""
    with pytest.raises(research.ResearchUnavailable, match="endpoint is invalid"):
        research.run_research("AAPL", date(2026, 12, 4), "ollama", "user", None, None,
                              "openai/gpt-4.1", "qwen3:8b", "http://user:secret@localhost:11434/v1")


@pytest.mark.parametrize(("provider", "graph_provider", "model", "endpoint"),
                         [("ollama", "ollama", "qwen3:8b", "http://localhost:11434/v1"),
                          ("lm_studio", "openai_compatible", "local/model", "http://localhost:1234/v1")])
def test_worker_uses_local_graph_provider(monkeypatch, tmp_path, provider, graph_provider, model, endpoint):
    """Pass the local endpoint and model to both graph tiers.

    Args:
        monkeypatch: Pytest patch fixture.
        tmp_path: Pytest temporary directory fixture.
        provider: Dialog provider value.
        graph_provider: Installed TradingAgents provider name.
        model: Backend model identifier.
        endpoint: Backend endpoint URL.
    """
    from tradingagents import default_config  # type: ignore[import-untyped]
    from tradingagents.graph import trading_graph  # type: ignore[import-untyped]

    seen = []

    class FakeGraph:
        """Record graph configuration without making model calls."""

        def __init__(self, config):
            """Capture provider settings.

            Args:
                config: TradingAgents graph configuration.
            """
            seen.append(config)

        def propagate(self, symbol, analysis_date):
            """Return deterministic report content.

            Args:
                symbol: Market ticker.
                analysis_date: Requested date.

            Returns:
                Fake graph state and signal.
            """
            return {"market_report": "Local market report"}, "Hold"

    monkeypatch.setattr(default_config, "build_default_config", lambda: {})
    monkeypatch.setattr(trading_graph, "TradingAgentsGraph", FakeGraph)
    monkeypatch.setenv("TRADINGAGENTS_LOCAL_BASE_URL", endpoint)
    output = tmp_path / "report.json"
    worker.generate_report("AAPL", "2026-12-04", provider, model, output)
    assert seen[0]["llm_provider"] == graph_provider
    assert seen[0]["backend_url"] == endpoint
    assert seen[0]["quick_think_backend_url"] == endpoint
    assert seen[0]["deep_think_backend_url"] == endpoint
    assert seen[0]["quick_think_llm"] == model
    assert seen[0]["deep_think_llm"] == model
    from tradingagents.llm_clients import create_tier_client  # type: ignore[import-untyped]

    for tier in ("quick", "deep"):
        llm = create_tier_client(seen[0], tier).get_llm()
        assert str(llm.openai_api_base).rstrip("/") == endpoint
        assert llm.model_name == model
        assert llm.openai_api_key.get_secret_value()
    assert json.loads(output.read_text()) == {"sections": {"Market": "Local market report"}, "signal": "Hold"}


def test_position_report_preserves_graph_context_and_decision_sections(monkeypatch, tmp_path):
    """Show the supplied position and the graph stages that use it.

    Args:
        monkeypatch: Pytest patch fixture.
        tmp_path: Temporary snapshot and result directory.
    """
    from tradingagents import default_config  # type: ignore[import-untyped]
    from tradingagents.graph import trading_graph  # type: ignore[import-untyped]

    class FakeGraph:
        """Return representative TradingAgents state without provider calls."""

        def __init__(self, config):
            """Accept the worker's graph configuration.

            Args:
                config: Provider and model settings.
            """
            self.config = config

        def propagate(self, symbol, analysis_date, portfolio):
            """Keep the portfolio prompt in the returned graph state.

            Args:
                symbol: Analyzed ticker.
                analysis_date: Analysis date.
                portfolio: Validated account snapshot.

            Returns:
                Representative graph state and rating.
            """
            context = portfolio.render(symbol)
            assert "2 units" in context
            assert "average price 100.00" in context
            assert "Current unrealized P&L: 20.00 USD" in context
            return {"portfolio_context": context, "market_report": "Market evidence",
                    "trader_investment_plan": "Trader weighs the existing position",
                    "risk_debate_state": {"history": "Risk weighs the existing position"},
                    "final_trade_decision": "Hold the position"}, "Hold"

    monkeypatch.setattr(default_config, "build_default_config", lambda: {})
    monkeypatch.setattr(trading_graph, "TradingAgentsGraph", FakeGraph)
    snapshot = {"positions": [{"ticker": "AAPL", "quantity": "2", "average_price": "100"}],
                "cash": "500", "currency": "USD", "unrealized_pl": "20.00",
                "quote_source": "SIMULATED", "captured_at": "2026-12-07T00:00:00+00:00"}
    context_path = tmp_path / "position.json"
    output = tmp_path / "report.json"
    context_path.write_text(json.dumps(snapshot), encoding="utf-8")
    worker.generate_report("AAPL", "2026-12-07", "openai", "openai/gpt-4.1", output, context_path)
    result = json.loads(output.read_text(encoding="utf-8"))
    assert result["sections"]["Trader proposal"] == "Trader weighs the existing position"
    assert result["sections"]["Risk review"] == "Risk weighs the existing position"
    assert result["sections"]["Decision"] == "Hold the position"


@pytest.mark.parametrize(("signal", "verdict"),
                         [("Buy", "Buy"), ("Overweight", "Buy"), ("Hold", "Hold"),
                          ("Underweight", "Don't Buy"), ("Sell", "Don't Buy"), ("REVIEW", None)])
def test_final_verdict_preserves_tradingagents_rating(monkeypatch, tmp_path, signal, verdict):
    """Summarize Markets signals without suggesting a sale of unowned shares.

    Args:
        monkeypatch: Pytest patch fixture.
        tmp_path: Pytest temporary directory fixture.
        signal: TradingAgents final rating.
        verdict: Expected three-way summary, if any.
    """
    def fake_run(command, **_kwargs):
        """Write the selected rating as a worker result.

        Args:
            command: Worker argument list.
            **_kwargs: Unused process options.

        Returns:
            Successful fake process result.
        """
        Path(command[-1]).write_text(json.dumps({"sections": {"Decision": "Final report"}, "signal": signal}))
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(research.Path, "home", lambda: tmp_path)
    monkeypatch.setattr(research.subprocess, "run", fake_run)
    report = research.run_research("AAPL", date(2026, 12, 4), "openai", "user", "test-key", None, "openai/gpt-4.1")
    assert report["rating"] == signal
    assert report["verdict"] == verdict


@pytest.mark.parametrize("signal", ["Underweight", "Sell"])
def test_portfolio_final_verdict_can_recommend_sell(monkeypatch, tmp_path, signal):
    """Preserve Sell when the analysis includes an owned position.

    Args:
        monkeypatch: Pytest patch fixture.
        tmp_path: Pytest temporary directory fixture.
        signal: TradingAgents bearish rating.
    """
    def fake_run(command, **_kwargs):
        """Write a bearish worker result.

        Args:
            command: Worker argument list.
            **_kwargs: Unused process options.

        Returns:
            Successful fake process result.
        """
        Path(command[-2]).write_text(json.dumps({"sections": {"Decision": "Final report"}, "signal": signal}))
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(research.Path, "home", lambda: tmp_path)
    monkeypatch.setattr(research.subprocess, "run", fake_run)
    position_context = {"positions": [{"ticker": "AAPL", "quantity": "2", "average_price": "100"}]}
    report = research.run_research("AAPL", date(2026, 12, 4), "openai", "user", "test-key", None,
                                   "openai/gpt-4.1", position_context=position_context)
    assert report["rating"] == signal
    assert report["verdict"] == "Sell"
