"""Alpaca's exchange clock for current regular-session close decisions."""

from datetime import UTC, datetime

import httpx

from app.market_data.sessions import NEW_YORK


async def session_close(api_key: str, secret_key: str, now: datetime) -> datetime | None:
    """Read today's actual exchange close, including early-close sessions.

    Args:
        api_key: Server-side Alpaca key.
        secret_key: Server-side Alpaca secret.
        now: Current UTC instant.

    Returns:
        UTC close when Alpaca reports the current session open, otherwise None.

    Raises:
        ValueError: Provider clock is unavailable or malformed.
    """
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            response = await client.get(
                "https://paper-api.alpaca.markets/v2/clock",
                headers={"APCA-API-KEY-ID": api_key, "APCA-API-SECRET-KEY": secret_key},
            )
            response.raise_for_status()
            value = response.json()
        if type(value.get("is_open")) is not bool:
            raise ValueError("Alpaca clock has no session state")
        if not value["is_open"]:
            return None
        close = datetime.fromisoformat(str(value["next_close"]).replace("Z", "+00:00"))
        if close.tzinfo is None or close.astimezone(NEW_YORK).date() != now.astimezone(NEW_YORK).date():
            raise ValueError("Alpaca clock close is invalid")
        return close.astimezone(UTC)
    except (httpx.HTTPError, KeyError, TypeError, AttributeError) as exc:
        raise ValueError("Alpaca session clock is unavailable") from exc
