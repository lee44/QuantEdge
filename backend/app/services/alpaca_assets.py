"""Read the Alpaca asset catalog for Markets ticker search."""

import json
from urllib.parse import quote
from urllib.request import Request, urlopen


def get_alpaca_asset(symbol: str, api_key: str, secret_key: str) -> dict[str, object]:
    """Read every field in Alpaca's asset record for one ticker.

    Args:
        symbol: Validated ticker symbol.
        api_key: Server-side Alpaca API key.
        secret_key: Server-side Alpaca secret key.

    Returns:
        Complete Alpaca asset response.
    """
    request = Request(
        f"https://paper-api.alpaca.markets/v2/assets/{quote(symbol)}",
        headers={"APCA-API-KEY-ID": api_key, "APCA-API-SECRET-KEY": secret_key},
    )
    with urlopen(request, timeout=8) as response:
        result: dict[str, object] = json.load(response)
    return result


def search_alpaca_assets(query: str, api_key: str, secret_key: str) -> list[dict[str, str]]:
    """Search active Alpaca US equities by ticker or company name.

    Args:
        query: Search text supplied by the user.
        api_key: Server-side Alpaca API key.
        secret_key: Server-side Alpaca secret key.

    Returns:
        Up to 30 matching Alpaca assets ordered by ticker.
    """
    request = Request(
        "https://paper-api.alpaca.markets/v2/assets?status=active&asset_class=us_equity",
        headers={"APCA-API-KEY-ID": api_key, "APCA-API-SECRET-KEY": secret_key},
    )
    with urlopen(request, timeout=10) as response:
        catalog = json.load(response)
    needle = query.casefold()
    return sorted(
        (
            {"symbol": asset["symbol"], "name": asset.get("name", "")}
            for asset in catalog
            if asset.get("class") == "us_equity"
            and asset.get("status") == "active"
            and (needle in asset.get("symbol", "").casefold() or needle in asset.get("name", "").casefold())
        ),
        key=lambda asset: (asset["symbol"].casefold() != needle, asset["symbol"]),
    )[:30]
