"""Deterministic checks for fresh fear evidence and market confirmation."""

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.market_data.sessions import NEW_YORK
from app.services import fear_news
from app.services.fear_news import FearNewsAssessment
from app.strategies.fear_rebound import entry_signal


def test_headlines_require_exact_symbol_freshness_and_unique_ids(monkeypatch: pytest.MonkeyPatch) -> None:
    """A provider batch cannot score a different ticker or expired article.

    Args:
        monkeypatch: Test-scoped provider replacement.

    Returns:
        None.
    """
    now = datetime(2026, 12, 10, 16, tzinfo=UTC)
    articles = [
        {"id": "right", "symbols": ["AAPL"], "headline": "Uncertain outlook", "created_at": (now - timedelta(minutes=5)).isoformat()},
        {"id": "right", "symbols": ["AAPL"], "headline": "Duplicate", "created_at": (now - timedelta(minutes=5)).isoformat()},
        {"id": "wrong", "symbols": ["MSFT"], "headline": "Other company", "created_at": now.isoformat()},
        {"id": "bad-symbol-shape", "symbols": "AAPL", "headline": "Malformed symbol list", "created_at": now.isoformat()},
        {"id": "old", "symbols": ["AAPL"], "headline": "Old concern", "created_at": (now - timedelta(minutes=61)).isoformat()},
        {"id": "future", "symbols": ["AAPL"], "headline": "Future", "created_at": (now + timedelta(minutes=1)).isoformat()},
    ]
    monkeypatch.setattr(fear_news, "_get", lambda *_args: {"news": articles})
    result = fear_news._fresh_headlines("AAPL", "fake", "fake", now)
    assert [row["id"] for row in result] == ["right"]


@pytest.mark.parametrize("content", [
    '```json {"fear": 90} ```',
    '{"fear": true, "uncertainty": 80, "transient": 70, "article_ids": ["one"]}',
    '{"fear": 101, "uncertainty": 80, "transient": 70, "article_ids": ["one"]}',
    '{"fear": 90, "uncertainty": 80, "transient": 70, "article_ids": ["other"]}',
    '{"fear": 90, "uncertainty": 80, "transient": 70, "article_ids": []}',
])
def test_model_output_rejects_untrusted_or_invalid_evidence(content: str) -> None:
    """Malformed scores and uncited claims never reach the strategy.

    Args:
        content: Invalid local model response.

    Returns:
        None.
    """
    with pytest.raises(ValueError):
        fear_news._parse_assessment(content, {"one"}, datetime.now(UTC))


def test_missing_local_configuration_fails_before_provider_reads(monkeypatch: pytest.MonkeyPatch) -> None:
    """An absent local provider cannot silently fall back to a remote model.

    Args:
        monkeypatch: Test-scoped provider replacement.

    Returns:
        None.
    """
    get_news = Mock(side_effect=AssertionError("news must not be read"))
    monkeypatch.setattr(fear_news, "_get", get_news)
    credentials = SimpleNamespace(get=lambda _user, _name: None)
    with pytest.raises(ValueError, match="Ollama or LM Studio"):
        asyncio.run(fear_news.assess_fear_news("owner", "AAPL", credentials, object(), datetime.now(UTC)))
    get_news.assert_not_called()


def _market_bars(now: datetime) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    """Build completed daily and same-session minute bars with a rebound.

    Args:
        now: Regular-session evaluation instant.

    Returns:
        Daily and minute provider bar fixtures.
    """
    daily = [
        {"t": (now - timedelta(days=7 - index)).isoformat(), "c": str(100 + index)}
        for index in range(6)
    ]
    eastern = now.astimezone(NEW_YORK)
    first = eastern.replace(hour=10, minute=30, second=0, microsecond=0)
    minute = []
    for index in range(30):
        minute.append({
            "t": (first + timedelta(minutes=index)).astimezone(UTC).isoformat(),
            "o": "100", "l": "99" if index == 10 else "99.5",
            "c": "99.5", "v": 200 if index >= 25 else 100,
        })
    return daily, minute


def test_entry_requires_fear_trend_rebound_volume_and_fresh_market_data() -> None:
    """Every required market confirmation must hold for an automated entry.

    Returns:
        None.
    """
    now = datetime(2026, 12, 10, 16, 1, tzinfo=UTC)
    daily, minute = _market_bars(now)
    assessment = FearNewsAssessment(85, 80, 75, ("one",), now - timedelta(minutes=5))
    quote_at = now - timedelta(seconds=30)
    assert entry_signal(assessment, daily, minute, quote_at, now)
    assert not entry_signal(FearNewsAssessment(69, 80, 75, ("one",), assessment.latest_at), daily, minute, quote_at, now)
    assert not entry_signal(FearNewsAssessment(85, 80, 75, ("one",), now - timedelta(minutes=61)), daily, minute, quote_at, now)
    assert not entry_signal(assessment, daily, minute, now - timedelta(minutes=4), now)
    low_volume = [dict(bar, v=100) for bar in minute]
    assert not entry_signal(assessment, daily, low_volume, quote_at, now)
    declining = [dict(bar, c=str(106 - index)) for index, bar in enumerate(daily)]
    assert not entry_signal(assessment, declining, minute, quote_at, now)
    no_rebound = [dict(bar, c="99") for bar in minute]
    assert not entry_signal(assessment, daily, no_rebound, quote_at, now)


def test_entry_refuses_closed_market_and_stale_minute_bar() -> None:
    """News alone cannot trigger an entry outside fresh regular-session data.

    Returns:
        None.
    """
    now = datetime(2026, 12, 10, 16, 1, tzinfo=UTC)
    daily, minute = _market_bars(now)
    assessment = FearNewsAssessment(85, 80, 75, ("one",), now)
    assert not entry_signal(assessment, daily, minute, now, now.replace(hour=21))
    stale = [dict(bar, t=(datetime.fromisoformat(str(bar["t"])) - timedelta(minutes=10)).isoformat()) for bar in minute]
    assert not entry_signal(assessment, daily, stale, now, now)


def test_entry_rejects_future_evidence_and_premarket_dip() -> None:
    """Provider clock errors and premarket prints cannot create an entry.

    Returns:
        None.
    """
    now = datetime(2026, 12, 10, 16, 1, tzinfo=UTC)
    daily, minute = _market_bars(now)
    assessment = FearNewsAssessment(85, 80, 75, ("one",), now)
    assert not entry_signal(assessment, daily, minute, now + timedelta(minutes=2), now)
    future_news = FearNewsAssessment(85, 80, 75, ("one",), now + timedelta(minutes=2))
    assert not entry_signal(future_news, daily, minute, now, now)
    no_regular_dip = [dict(bar, l="99.8") for bar in minute]
    premarket = {"t": datetime(2026, 12, 10, 13, tzinfo=UTC).isoformat(), "o": "100", "l": "90", "c": "100", "v": 100}
    assert not entry_signal(assessment, daily, [premarket, *no_regular_dip], now, now)
