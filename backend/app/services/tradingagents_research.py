"""Isolated adapter for the installed TradingAgents Python graph."""

from __future__ import annotations

import json
import importlib.util
import os
import subprocess
import sys
from datetime import UTC, date, datetime
from hashlib import sha256
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit
from uuid import uuid4

ResearchProvider = Literal["openai", "tauric", "ollama", "lm_studio"]


class ResearchUnavailable(Exception):
    """Raised when TradingAgents cannot produce a research report."""


def _research_python() -> str:
    """Select an interpreter with the optional TradingAgents package installed.

    Returns:
        Python executable for the isolated research worker.

    Raises:
        ResearchUnavailable: Neither the server nor its project environment has TradingAgents.
    """
    if importlib.util.find_spec("tradingagents") is not None:
        return sys.executable
    backend_root = Path(__file__).resolve().parents[2]
    venv_root = backend_root / ".venv"
    candidate = venv_root / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    package_installed = ((venv_root / "Lib/site-packages/tradingagents").is_dir()
                         if os.name == "nt" else any((venv_root / "lib").glob("python*/site-packages/tradingagents")))
    if candidate.is_file() and package_installed:
        return str(candidate)
    raise ResearchUnavailable("TradingAgents is not installed in the backend Python environment")


def run_research(symbol: str, analysis_date: date, provider: ResearchProvider, user_id: str,
                 openai_key: str | None, tauric_key: str | None, openai_model: str,
                 ollama_model: str | None = None, ollama_base_url: str = "http://localhost:11434/v1",
                 lm_studio_model: str | None = None, lm_studio_base_url: str = "http://localhost:1234/v1",
                 quick: bool = False, position_context: dict[str, object] | None = None) -> dict[str, object]:
    """Run the installed TradingAgents graph in a separate backend process.

    Args:
        symbol: Validated market ticker.
        analysis_date: Requested date.
        provider: Selected model provider.
        user_id: Authenticated account identifier.
        openai_key: Server-side OpenAI API key.
        tauric_key: Server-side Tauric API key, unused by this graph version.
        openai_model: Configured OpenAI model identifier.
        ollama_model: Model ID served by Ollama.
        ollama_base_url: Ollama OpenAI-compatible endpoint.
        lm_studio_model: Model ID served by LM Studio.
        lm_studio_base_url: LM Studio OpenAI-compatible endpoint.
        position_context: Server-sourced position snapshot, when requested.
        quick: Run the reduced analyst/debate workflow.

    Returns:
        Research sections and provider provenance.
    """
    if provider == "tauric":
        raise ResearchUnavailable("The installed TradingAgents Python backend does not support Tauric as a model provider")
    if provider == "openai" and not openai_key:
        raise ResearchUnavailable("OpenAI research is not configured")
    model = {"openai": openai_model, "ollama": ollama_model, "lm_studio": lm_studio_model}[provider]
    if not model or not model.strip():
        raise ResearchUnavailable(f"{provider} research model is not configured on the backend")
    endpoint = {"openai": None, "ollama": ollama_base_url, "lm_studio": lm_studio_base_url}[provider]
    if endpoint is not None:
        parsed = urlsplit(endpoint)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ResearchUnavailable(f"{provider} backend endpoint is invalid")
    user_root = Path.home() / ".quantedge" / "research" / sha256(user_id.encode()).hexdigest()
    try:
        user_root.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise ResearchUnavailable("TradingAgents research storage is not writable") from exc
    environment = os.environ.copy()
    for name in ("ALPACA_API_KEY", "ALPACA_SECRET_KEY", "ALPACA_PAPER_API_KEY", "ALPACA_PAPER_SECRET_KEY", "ALPACA_LIVE_API_KEY", "ALPACA_LIVE_SECRET_KEY", "CREDENTIAL_ENCRYPTION_KEY"):
        environment.pop(name, None)
    for name in ("OPENAI_API_KEY", "TAURIC_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "DEEPSEEK_API_KEY", "OPENROUTER_API_KEY", "OPENAI_COMPATIBLE_API_KEY", "TRADINGAGENTS_MODEL_API_KEY"):
        # Empty values prevent TradingAgents' dotenv loader from restoring other provider keys.
        environment[name] = ""
    if provider == "openai":
        environment["OPENAI_API_KEY"] = openai_key or ""
    environment["TRADINGAGENTS_LOCAL_BASE_URL"] = endpoint or ""
    # Isolate vendor cache and memory per authenticated user.
    environment["TRADINGAGENTS_RESULTS_DIR"] = str(user_root / "results")
    environment["TRADINGAGENTS_CACHE_DIR"] = str(user_root / "cache")
    environment["TRADINGAGENTS_MEMORY_LOG_PATH"] = str(user_root / "memory.md")
    environment["PYTHONIOENCODING"] = "utf-8"
    environment["PYTHONPATH"] = os.pathsep.join((str(Path(__file__).resolve().parents[2]), environment.get("PYTHONPATH", "")))
    output_path = user_root / f"report-{uuid4().hex}.json"
    context_path = user_root / f"position-{uuid4().hex}.json" if position_context else None
    if context_path:
        context_path.write_text(json.dumps(position_context), encoding="utf-8")
    environment["TRADINGAGENTS_QUICK_REPORT"] = "1" if quick else "0"
    command = [_research_python(), "-m", "app.services.tradingagents_worker", symbol,
               analysis_date.isoformat(), provider, model.strip(), str(output_path)]
    if context_path:
        command.append(str(context_path))
    try:
        completed = subprocess.run(command, capture_output=True, text=True, encoding="utf-8",
                                   errors="replace", env=environment, timeout=600, check=False)
    except subprocess.TimeoutExpired as exc:
        raise ResearchUnavailable("TradingAgents research exceeded the ten-minute limit") from exc
    except OSError as exc:
        raise ResearchUnavailable("TradingAgents could not start") from exc
    finally:
        if context_path:
            context_path.unlink(missing_ok=True)
    if completed.returncode != 0 or not output_path.is_file():
        output_path.unlink(missing_ok=True)
        if provider in {"ollama", "lm_studio"}:
            raise ResearchUnavailable(f"{provider} research failed; check the local model server, model ID, and backend endpoint")
        raise ResearchUnavailable("TradingAgents could not complete the report; check backend configuration")
    try:
        result = json.loads(output_path.read_text(encoding="utf-8"))
        sections = result["sections"]
        signal = result["signal"]
        if not isinstance(sections, dict) or not all(isinstance(value, str) for value in sections.values()):
            raise ValueError("Invalid research sections")
        if signal not in {"Buy", "Overweight", "Hold", "Underweight", "Sell", "REVIEW"}:
            signal = "REVIEW"
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ResearchUnavailable("TradingAgents returned an invalid report") from exc
    finally:
        output_path.unlink(missing_ok=True)
    verdict = {"Buy": "Buy", "Overweight": "Buy", "Hold": "Hold",
               "Underweight": "Sell" if position_context else "Don't Buy",
               "Sell": "Sell" if position_context else "Don't Buy"}.get(signal)
    return {"symbol": symbol, "analysis_date": analysis_date.isoformat(),
            "generated_at": datetime.now(UTC).isoformat(), "rating": signal,
            "verdict": verdict,
            "provider": provider, "data_source": "TradingAgents vendor data; see report",
            "model": model.strip(), "sections": sections,
            "position_context": position_context,
            "disclaimer": "Research only. This report cannot place, modify, or cancel orders."}
