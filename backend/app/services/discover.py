"""Build bounded, provider-sourced stock discovery lists from Alpaca."""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from typing import Any
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from app.services.alpaca_assets import get_alpaca_asset
from app.services.alpaca_market import _get, alpaca_bars

_SYMBOL = re.compile(r"[A-Z][A-Z0-9.\-]{0,15}\Z")
_MIN_PRICE = Decimal("5")
_MAX_CANDIDATES = 16
_MAX_NEWS_PAGES = 3


def _stamp(value: object, fallback: datetime) -> str:
    """Normalize an Alpaca timestamp to UTC.

    Args:
        value: Provider timestamp.
        fallback: UTC instant used when the provider timestamp is missing.

    Returns:
        ISO 8601 UTC timestamp.
    """
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            raise ValueError("Timestamp lacks a timezone")
        return parsed.astimezone(UTC).isoformat().replace("+00:00", "Z")
    except (TypeError, ValueError):
        return fallback.isoformat().replace("+00:00", "Z")


def _positive_decimal(value: object) -> Decimal | None:
    """Read a finite positive provider number.

    Args:
        value: Provider number to parse.

    Returns:
        Positive decimal, or None for invalid input.
    """
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None
    return number if number.is_finite() and number > 0 else None


def _movers(api_key: str, secret_key: str) -> dict[str, Any]:
    """Fetch Alpaca's top stock movers.

    Args:
        api_key: Server-side Alpaca API key.
        secret_key: Server-side Alpaca secret key.

    Returns:
        Provider response with gainers and its update time.
    """
    response = _get("/v1beta1/screener/stocks/movers?top=20", api_key, secret_key)
    if not isinstance(response.get("gainers"), list):
        raise ValueError("Alpaca movers response is invalid")
    return response


def _most_active(api_key: str, secret_key: str) -> dict[str, Any]:
    """Fetch Alpaca's highest-volume stocks for a bounded trend universe.

    Args:
        api_key: Server-side Alpaca API key.
        secret_key: Server-side Alpaca secret key.

    Returns:
        Provider response with active symbols.
    """
    response = _get("/v1beta1/screener/stocks/most-actives?by=volume&top=20", api_key, secret_key)
    if not isinstance(response.get("most_actives"), list):
        raise ValueError("Alpaca most-actives response is invalid")
    return response


def _rising_rows(movers: dict[str, Any], now: datetime) -> list[dict[str, Any]]:
    """Filter real stock gainers by price and daily change.

    Args:
        movers: Alpaca movers response.
        now: Current UTC time.

    Returns:
        Ranked price rows.
    """
    rows: list[dict[str, Any]] = []
    as_of = _stamp(movers.get("last_updated"), now)
    for item in movers["gainers"]:
        if not isinstance(item, dict):
            continue
        symbol = item.get("symbol")
        price = _positive_decimal(item.get("price"))
        change = _positive_decimal(item.get("percent_change"))
        if not isinstance(symbol, str) or not _SYMBOL.fullmatch(symbol) or price is None or price < _MIN_PRICE or change is None:
            continue
        rows.append({
            "symbol": symbol, "price": float(price), "change_percent": float(change), "volume": None,
            "reason": f"Up {change:.1f}% from the previous close; Alpaca SIP top gainers, $5+ share price.",
            "as_of": as_of,
        })
    return sorted(rows, key=lambda row: row["change_percent"], reverse=True)[:10]


def _trend_row(symbol: str, api_key: str, secret_key: str, now: datetime, candidate_source: str) -> dict[str, Any] | None:
    """Evaluate one candidate against completed Alpaca IEX daily bars.

    Args:
        symbol: Alpaca screener candidate.
        api_key: Server-side Alpaca API key.
        secret_key: Server-side Alpaca secret key.
        now: Current UTC time.
        candidate_source: Alpaca feed that supplied the stock candidate.

    Returns:
        Qualifying seven-session trend row, or None.
    """
    bars = alpaca_bars(symbol, api_key, secret_key)
    eastern = now.astimezone(ZoneInfo("America/New_York"))
    completed: list[dict[str, Any]] = []
    for bar in bars:
        if not isinstance(bar, dict):
            continue
        bar_time = datetime.fromisoformat(str(bar["t"]).replace("Z", "+00:00"))
        bar_date = bar_time.astimezone(eastern.tzinfo).date() if bar_time.tzinfo else bar_time.date()
        if bar_date >= eastern.date() and eastern.hour < 16:
            continue
        completed.append(bar)
    if len(completed) < 20:
        return None
    latest = completed[-1]
    latest_time = datetime.fromisoformat(str(latest["t"]).replace("Z", "+00:00"))
    latest_date = latest_time.astimezone(eastern.tzinfo).date() if latest_time.tzinfo else latest_time.date()
    if (eastern.date() - latest_date).days > 7:
        return None
    closes = [_positive_decimal(bar.get("c")) for bar in completed[-20:]]
    if any(close is None for close in closes):
        return None
    values = [close for close in closes if close is not None]
    price = values[-1]
    prior = values[-8]
    change = (price - prior) / prior * 100
    if price < _MIN_PRICE or change < Decimal("2") or sum(values[-5:]) / 5 <= sum(values) / 20:
        return None
    volume = latest.get("v")
    volume_value = int(volume) if isinstance(volume, int | float) and volume >= 0 else None
    return {
        "symbol": symbol, "price": float(price), "change_percent": round(float(change), 2), "volume": volume_value,
        "reason": f"Up {change:.1f}% over 7 completed Alpaca IEX trading sessions; 5-session average above 20-session average. Candidate from {candidate_source}; scan capped at 16 symbols.",
        "as_of": _stamp(latest.get("t"), now),
    }


def _trend_rows(symbols: list[tuple[str, str]], api_key: str, secret_key: str, now: datetime) -> list[dict[str, Any]]:
    """Evaluate at most sixteen screener candidates with limited concurrency.

    Args:
        symbols: Candidate symbols and their Alpaca source in priority order.
        api_key: Server-side Alpaca API key.
        secret_key: Server-side Alpaca secret key.
        now: Current UTC time.

    Returns:
        Qualifying trend rows sorted by seven-session return.
    """
    rows: list[dict[str, Any]] = []
    successful = 0
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(_trend_row, symbol, api_key, secret_key, now, source) for symbol, source in symbols[:_MAX_CANDIDATES]]
        for future in as_completed(futures):
            try:
                row = future.result()
                successful += 1
            except (OSError, ValueError, KeyError, TypeError):
                continue
            if row is not None:
                rows.append(row)
    if symbols and successful == 0:
        raise ValueError("Alpaca IEX bars are unavailable for scanned candidates")
    return sorted(rows, key=lambda row: row["change_percent"], reverse=True)[:10]


def _news_rows(api_key: str, secret_key: str, now: datetime) -> list[dict[str, Any]]:
    """Rank tagged US equities in a bounded 24-hour Alpaca news sample.

    Args:
        api_key: Server-side Alpaca API key.
        secret_key: Server-side Alpaca secret key.
        now: Current UTC time.

    Returns:
        Ranked symbols with linked articles and publisher attribution.
    """
    grouped: dict[str, list[dict[str, str]]] = {}
    seen_ids: set[str] = set()
    token: str | None = None
    start_time = now - timedelta(hours=24)
    start = start_time.isoformat().replace("+00:00", "Z")
    end = now.isoformat().replace("+00:00", "Z")
    for _ in range(_MAX_NEWS_PAGES):
        params = {"start": start, "end": end, "sort": "desc", "limit": "50", "include_content": "false"}
        if token:
            params["page_token"] = token
        response = _get(f"/v1beta1/news?{urlencode(params)}", api_key, secret_key)
        articles = response.get("news")
        if not isinstance(articles, list):
            raise ValueError("Alpaca news response is invalid")
        for article in articles:
            if not isinstance(article, dict):
                continue
            article_id = article.get("id")
            if article_id is None or str(article_id) in seen_ids:
                continue
            seen_ids.add(str(article_id))
            url, headline = article.get("url"), article.get("headline")
            if not isinstance(url, str) or not url.startswith(("https://", "http://")) or not isinstance(headline, str) or not headline:
                continue
            try:
                published = datetime.fromisoformat(str(article.get("created_at")).replace("Z", "+00:00"))
                if published.tzinfo is None:
                    continue
                published = published.astimezone(UTC)
            except (TypeError, ValueError):
                continue
            if not start_time <= published <= now:
                continue
            published_at = _stamp(published, now)
            symbols = article.get("symbols")
            if not isinstance(symbols, list):
                continue
            for symbol in set(symbols):
                if isinstance(symbol, str) and _SYMBOL.fullmatch(symbol):
                    grouped.setdefault(symbol, []).append({
                        "headline": headline, "url": url, "source": str(article.get("source") or "Alpaca News"),
                        "published_at": published_at,
                    })
        next_token = response.get("next_page_token")
        if not isinstance(next_token, str) or not next_token or next_token == token:
            break
        token = next_token
    candidates = sorted(grouped, key=lambda symbol: (-len(grouped[symbol]), symbol))[:20]
    rows: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = {pool.submit(get_alpaca_asset, symbol, api_key, secret_key): symbol for symbol in candidates}
        validated = 0
        for future in as_completed(futures):
            symbol = futures[future]
            try:
                asset = future.result()
                validated += 1
            except (OSError, ValueError, KeyError):
                continue
            if asset.get("class") != "us_equity" or asset.get("status") != "active":
                continue
            articles = grouped[symbol]
            rows.append({
                "symbol": symbol, "article_count": len(articles),
                "reason": f"{len(articles)} linked articles in the past 24 hours among up to 150 recent Alpaca news items; count measures coverage, not sentiment.",
                "as_of": max(article["published_at"] for article in articles), "articles": articles[:3],
            })
    if candidates and validated == 0:
        raise ValueError("Alpaca equity validation is unavailable")
    return sorted(rows, key=lambda row: (-row["article_count"], row["symbol"]))[:10]


def build_discover(api_key: str, secret_key: str, now: datetime) -> dict[str, Any]:
    """Build independent discovery sections, reporting unavailable feeds.

    Args:
        api_key: Server-side Alpaca API key.
        secret_key: Server-side Alpaca secret key.
        now: Current UTC instant.

    Returns:
        Provider-sourced discovery lists and per-section errors.
    """
    result: dict[str, Any] = {
        "source": "ALPACA", "as_of": _stamp(now, now), "rising_today": [], "upward_trend": [], "in_news": [], "errors": {},
    }
    candidates: list[tuple[str, str]] = []
    try:
        movers = _movers(api_key, secret_key)
        result["rising_today"] = _rising_rows(movers, now)
        candidates.extend((item["symbol"], "Alpaca SIP movers") for item in movers["gainers"][:8] if isinstance(item, dict) and isinstance(item.get("symbol"), str))
    except (OSError, ValueError, KeyError, TypeError):
        result["errors"]["rising_today"] = "Alpaca top movers are unavailable or not included in this market-data subscription."
    try:
        active = _most_active(api_key, secret_key)
        candidates.extend((item["symbol"], "Alpaca SIP most-actives") for item in active["most_actives"][:8] if isinstance(item, dict) and isinstance(item.get("symbol"), str))
    except (OSError, ValueError, KeyError, TypeError):
        pass
    try:
        result["in_news"] = _news_rows(api_key, secret_key, now)
    except (OSError, ValueError, KeyError, TypeError):
        result["errors"]["in_news"] = "Alpaca news is unavailable or not included in this market-data subscription."
    if not candidates:
        candidates.extend((row["symbol"], "Alpaca News") for row in result["in_news"])
    unique_candidates: dict[str, str] = {}
    for symbol, source in candidates:
        if _SYMBOL.fullmatch(symbol):
            unique_candidates.setdefault(symbol, source)
    candidates = list(unique_candidates.items())[:_MAX_CANDIDATES]
    if not candidates:
        result["errors"]["upward_trend"] = "Alpaca SIP screener and recent-news equity candidates are unavailable."
    else:
        try:
            result["upward_trend"] = _trend_rows(candidates, api_key, secret_key, now)
        except (OSError, ValueError, KeyError, TypeError):
            result["errors"]["upward_trend"] = "Alpaca IEX history is unavailable for the scanned candidates."
    return result


@lru_cache(maxsize=8)
def cached_discover(api_key: str, secret_key: str, five_minute_bucket: int) -> dict[str, Any]:
    """Cache one bounded scan per credential set and five-minute window.

    Args:
        api_key: Server-side Alpaca API key.
        secret_key: Server-side Alpaca secret key.
        five_minute_bucket: Current UTC Unix time divided into five-minute windows.

    Returns:
        Cached provider-sourced discovery response.
    """
    return build_discover(api_key, secret_key, datetime.now(UTC))
