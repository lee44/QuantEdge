"""Alpaca catalog search behavior."""

from io import BytesIO
from unittest.mock import patch

from app.services.alpaca_assets import get_alpaca_asset, search_alpaca_assets


def test_search_alpaca_assets_uses_only_active_equities_and_matches_names() -> None:
    """Search Alpaca response data without a local symbol fallback."""
    payload = b'''[
      {"symbol":"AAPL","name":"Apple Inc","class":"us_equity","status":"active"},
      {"symbol":"APLE","name":"Apple Hospitality","class":"us_equity","status":"inactive"},
      {"symbol":"BTC/USD","name":"Apple Coin","class":"crypto","status":"active"}
    ]'''
    with patch("app.services.alpaca_assets.urlopen", return_value=BytesIO(payload)) as open_url:
        assert search_alpaca_assets("apple", "key", "secret") == [{"symbol": "AAPL", "name": "Apple Inc"}]
    request = open_url.call_args.args[0]
    assert request.full_url.startswith("https://paper-api.alpaca.markets/v2/assets?")
    assert request.get_header("Apca-api-key-id") == "key"


def test_get_alpaca_asset_preserves_all_response_fields() -> None:
    """Return Alpaca's complete asset record for the detail view."""
    payload = b'{"symbol":"AAPL","name":"Apple Inc","tradable":true,"attributes":["fractional_eh_enabled"]}'
    with patch("app.services.alpaca_assets.urlopen", return_value=BytesIO(payload)) as open_url:
        assert get_alpaca_asset("AAPL", "key", "secret") == {
            "symbol": "AAPL", "name": "Apple Inc", "tradable": True,
            "attributes": ["fractional_eh_enabled"],
        }
    assert open_url.call_args.args[0].full_url.endswith("/v2/assets/AAPL")
