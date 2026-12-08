"""Read bounded Alpaca market data for the Markets detail card."""

import json
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen


def _get(path: str, api_key: str, secret_key: str) -> dict[str, object]:
    """Fetch one Alpaca market data response.

    Args:
        path: Validated Alpaca data API path and query.
        api_key: Server-side Alpaca API key.
        secret_key: Server-side Alpaca secret key.

    Returns:
        Parsed Alpaca response.
    """
    request = Request(
        f"https://data.alpaca.markets{path}",
        headers={"APCA-API-KEY-ID": api_key, "APCA-API-SECRET-KEY": secret_key},
    )
    with urlopen(request, timeout=8) as response:
        result: dict[str, object] = json.load(response)
    return result


def alpaca_quote(symbol: str, api_key: str, secret_key: str) -> dict[str, object]:
    """Read the latest IEX bid and ask for one ticker.

    Args:
        symbol: Validated ticker symbol.
        api_key: Server-side Alpaca API key.
        secret_key: Server-side Alpaca secret key.

    Returns:
        Alpaca quote object.
    """
    result = _get(f"/v2/stocks/{quote(symbol)}/quotes/latest?feed=iex", api_key, secret_key)
    value = result.get("quote")
    if not isinstance(value, dict):
        raise ValueError("Alpaca quote missing")
    return value


def alpaca_snapshot(symbol: str, api_key: str, secret_key: str) -> dict[str, object]:
    """Read Alpaca's complete IEX stock snapshot.

    Args:
        symbol: Validated ticker symbol.
        api_key: Server-side Alpaca API key.
        secret_key: Server-side Alpaca secret key.

    Returns:
        Latest trade, quote, minute bar, daily bar, and prior daily bar.
    """
    return _get(f"/v2/stocks/{quote(symbol)}/snapshot?feed=iex", api_key, secret_key)


def alpaca_bars(symbol: str, api_key: str, secret_key: str) -> list[dict[str, object]]:
    """Read enough daily IEX bars for the Markets one-year chart.

    Args:
        symbol: Validated ticker symbol.
        api_key: Server-side Alpaca API key.
        secret_key: Server-side Alpaca secret key.

    Returns:
        Daily bars in chronological order.
    """
    start = (datetime.now(UTC) - timedelta(days=370)).date().isoformat()
    params = urlencode({"timeframe": "1Day", "feed": "iex", "limit": 400, "start": start, "sort": "desc"})
    result = _get(f"/v2/stocks/{quote(symbol)}/bars?{params}", api_key, secret_key)
    value = result.get("bars")
    if not isinstance(value, list):
        raise ValueError("Alpaca bars missing")
    return list(reversed(value))


def alpaca_intraday_bars(symbol: str, period: str, api_key: str, secret_key: str) -> list[dict[str, object]]:
    """Read IEX intraday bars for a short Markets chart period.

    Args:
        symbol: Validated ticker symbol.
        period: Today or trailing seven days.
        api_key: Server-side Alpaca API key.
        secret_key: Server-side Alpaca secret key.

    Returns:
        Intraday bars in chronological order.
    """
    now = datetime.now(UTC)
    if period == "today":
        eastern = now.astimezone(ZoneInfo("America/New_York"))
        # Include prior sessions so the chart remains useful before the next
        # Eastern trading session has produced its first IEX bar.
        start = (eastern - timedelta(days=5)).replace(hour=0, minute=0, second=0, microsecond=0).astimezone(UTC)
    elif period == "7d":
        start = now - timedelta(days=7)
    else:
        raise ValueError("Invalid intraday period")
    params = urlencode({
        "timeframe": "15Min" if period == "7d" else "1Min",
        "feed": "iex",
        "limit": 1000,
        "start": start.isoformat().replace("+00:00", "Z"),
        "sort": "desc",
    })
    result = _get(f"/v2/stocks/{quote(symbol)}/bars?{params}", api_key, secret_key)
    value = result.get("bars")
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError("Alpaca intraday bars missing")
    if period == "today" and value:
        latest = datetime.fromisoformat(value[0]["t"].replace("Z", "+00:00")).astimezone(ZoneInfo("America/New_York")).date()
        value = [bar for bar in value if datetime.fromisoformat(bar["t"].replace("Z", "+00:00")).astimezone(ZoneInfo("America/New_York")).date() == latest]
    return list(reversed(value))


def alpaca_hourly_bars(symbol: str, api_key: str, secret_key: str) -> list[dict[str, object]]:
    """Read completed full-hour IEX candles during regular equity sessions.

    Args:
        symbol: Validated ticker symbol.
        api_key: Server-side Alpaca API key.
        secret_key: Server-side Alpaca secret key.

    Returns:
        Chronological hourly bars with UTC timestamps at the hour start.
    """
    now = datetime.now(UTC)
    start = now - timedelta(days=45)
    params = urlencode({
        "timeframe": "1Hour",
        "feed": "iex",
        "limit": 500,
        "start": start.isoformat().replace("+00:00", "Z"),
        "sort": "desc",
    })
    result = _get(f"/v2/stocks/{quote(symbol)}/bars?{params}", api_key, secret_key)
    value = result.get("bars")
    if not isinstance(value, list):
        raise ValueError("Alpaca hourly bars missing")
    completed: list[dict[str, object]] = []
    for bar in reversed(value):
        if not isinstance(bar, dict) or not isinstance(bar.get("t"), str):
            raise ValueError("Invalid Alpaca hourly bar")
        stamp = datetime.fromisoformat(bar["t"].replace("Z", "+00:00")).astimezone(UTC)
        eastern = stamp.astimezone(ZoneInfo("America/New_York"))
        # Alpaca hourly bars are clock aligned; the 09:00 bar mixes premarket
        # and the opening half hour, so only complete regular-session hours qualify.
        if 10 <= eastern.hour < 16 and eastern.minute == 0 and stamp + timedelta(hours=1) <= now:
            completed.append(bar)
    return completed
