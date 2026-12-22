"""Subprocess entry point for isolated TradingAgents Python research."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path


def generate_report(symbol: str, analysis_date: str, provider: str, model: str, output_path: Path,
                    context_path: Path | None = None, mode: str = "full") -> None:
    """Generate a full TradingAgents report without sharing package globals.

    Args:
        symbol: Validated market ticker.
        analysis_date: Requested research date.
        provider: Backend-selected model provider.
        model: Model identifier served by that provider.
        output_path: Private JSON result path for the parent process.
        context_path: Private server-sourced position snapshot, if supplied.
        mode: ``quick`` for the reduced workflow, otherwise the full workflow.
    """
    if provider == "lm_studio":
        # TradingAgents uses an OpenAI-compatible client for LM Studio. The
        # client requires a key-shaped value, but LM Studio does not use it.
        os.environ["OPENAI_API_KEY"] = "lm-studio-local"

    from tradingagents.default_config import build_default_config  # type: ignore[import-untyped]
    from tradingagents.graph.trading_graph import TradingAgentsGraph  # type: ignore[import-untyped]
    from tradingagents.portfolio import PortfolioContext  # type: ignore[import-untyped]

    graph_provider = {"openai": "openai", "ollama": "ollama", "lm_studio": "openai_compatible"}[provider]
    endpoint = os.environ.get("TRADINGAGENTS_LOCAL_BASE_URL") or None
    config = build_default_config()
    config.update({"llm_provider": graph_provider, "backend_url": endpoint,
                   "quick_think_backend_url": endpoint, "deep_think_backend_url": endpoint,
                   "quick_think_provider": graph_provider,
                   "deep_think_provider": graph_provider, "quick_think_llm": model.removeprefix("openai/") if provider == "openai" else model,
                   "deep_think_llm": model.removeprefix("openai/") if provider == "openai" else model,
                   "checkpoint_enabled": False})
    quick = mode == "quick" or os.environ.get("TRADINGAGENTS_QUICK_REPORT") == "1"
    if quick:
        config.update({"max_debate_rounds": 1, "max_risk_discuss_rounds": 1})
    selected_analysts = ("market", "news") if quick else ("market", "social", "news", "fundamentals")
    try:
        graph = TradingAgentsGraph(selected_analysts=selected_analysts, config=config)
    except TypeError as exc:
        # Older TradingAgents builds and deterministic test doubles accept only
        # the original config argument; retain compatibility for full reports.
        if quick or "selected_analysts" not in str(exc):
            raise
        graph = TradingAgentsGraph(config=config)
    context = None
    if context_path:
        snapshot = json.loads(context_path.read_text(encoding="utf-8"))
        class PositionPortfolioContext(PortfolioContext):
            """Include current unrealized P&L in the graph's position prompt."""

            def render(self, ticker: str) -> str:
                """Render holdings with the source account's current P&L.

                Args:
                    ticker: Analyzed symbol.

                Returns:
                    Portfolio prompt including unrealized P&L.
                """
                return (super().render(ticker)
                        + f"\n- Current unrealized P&L: {snapshot['unrealized_pl']} USD"
                        + f"\n- Position snapshot: {snapshot['captured_at']}; quote source: {snapshot['quote_source']}")

        context = PositionPortfolioContext.model_validate(snapshot)
    state, signal = graph.propagate(symbol, analysis_date, portfolio=context) if context else graph.propagate(symbol, analysis_date)
    if context and state.get("portfolio_context") != context.render(symbol):
        raise ValueError("TradingAgents did not retain the supplied portfolio context")
    sections = {title: str(state.get(key, ""))[:30_000]
                for title, key in (("Market", "market_report"), ("Sentiment", "sentiment_report"),
                                   ("News", "news_report"), ("Fundamentals", "fundamentals_report"),
                                   ("Research plan", "investment_plan"),
                                   ("Trader proposal", "trader_investment_plan")) if state.get(key)}
    risk_state = state.get("risk_debate_state")
    if isinstance(risk_state, dict) and risk_state.get("history"):
        sections["Risk review"] = str(risk_state["history"])[:30_000]
    if state.get("final_trade_decision"):
        sections["Decision"] = str(state["final_trade_decision"])[:30_000]
    if not sections:
        raise ValueError("TradingAgents produced no report sections")
    output_path.write_text(json.dumps({"sections": sections, "signal": signal}), encoding="utf-8")


if __name__ == "__main__":
    generate_report(sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4], Path(sys.argv[5]),
                    Path(sys.argv[6]) if len(sys.argv) > 6 and sys.argv[6] else None,
                    sys.argv[7] if len(sys.argv) > 7 else "full")
