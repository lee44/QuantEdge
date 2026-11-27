"""Compare a downloaded archive with Alpaca IEX and SIP historical bars.

Usage:
  python scripts/verify_historical_feed.py --file ..\market_data\stocks_bars_1m.parquet --symbol AAPL --date 2024-01-03

Set ALPACA_API_KEY and ALPACA_SECRET_KEY in the environment. This does not
prove provenance, but repeated exact matches against SIP and mismatches
against IEX are strong evidence of the feed used to create an archive.
"""
from __future__ import annotations

import argparse
import os
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import requests


def archive_rows(path: str, symbol: str, day: date) -> list[dict[str, object]]:
    import pyarrow.dataset as ds

    table = ds.dataset(path, format="parquet").to_table(
        filter=(ds.field("ticker") == symbol.upper())
        & (ds.field("timestamp") >= datetime(day.year, day.month, day.day, tzinfo=timezone.utc))
        & (ds.field("timestamp") < datetime.combine(day + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc)),
        columns=["timestamp", "open", "high", "low", "close", "volume", "trade_count", "vol_weighted_avg_price"],
    )
    return sorted(table.to_pylist(), key=lambda row: row["timestamp"])


def alpaca_rows(symbol: str, day: date, feed: str, key: str, secret: str) -> list[dict[str, object]]:
    response = requests.get(
        f"https://data.alpaca.markets/v2/stocks/{symbol.upper()}/bars",
        params={"timeframe": "1Min", "start": f"{day.isoformat()}T00:00:00Z", "end": f"{day.isoformat()}T23:59:59Z", "feed": feed, "limit": 10000, "sort": "asc"},
        headers={"APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": secret},
        timeout=60,
    )
    response.raise_for_status()
    return response.json().get("bars", [])


def comparable(row: dict[str, object]) -> tuple[Decimal, Decimal, Decimal, Decimal, int, int, Decimal]:
    def value(long_name: str, short_name: str) -> object:
        return row.get(long_name, row.get(short_name))

    return (Decimal(str(value("open", "o"))), Decimal(str(value("high", "h"))), Decimal(str(value("low", "l"))), Decimal(str(value("close", "c"))), int(value("volume", "v") or 0), int(value("trade_count", "n") or 0), Decimal(str(value("vol_weighted_avg_price", "vw") or 0)))


def timestamp(row: dict[str, object]) -> datetime:
    value = row.get("timestamp", row.get("t"))
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc)
    return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(timezone.utc)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--file", required=True)
    parser.add_argument("--symbol", required=True)
    parser.add_argument("--date", required=True, type=date.fromisoformat)
    args = parser.parse_args()
    key, secret = os.environ.get("ALPACA_API_KEY"), os.environ.get("ALPACA_SECRET_KEY")
    if not key or not secret:
        raise SystemExit("ALPACA_API_KEY and ALPACA_SECRET_KEY are required")
    archive = archive_rows(args.file, args.symbol, args.date)
    print(f"Archive rows: {len(archive)}")
    for feed in ("iex", "sip"):
        remote = alpaca_rows(args.symbol, args.date, feed, key, secret)
        remote_by_timestamp = {timestamp(row): row for row in remote}
        shared = [(row, remote_by_timestamp[timestamp(row)]) for row in archive if timestamp(row) in remote_by_timestamp]
        matches = sum(comparable(archive_row) == comparable(remote_row) for archive_row, remote_row in shared)
        print(f"{feed}: rows={len(remote)} shared_timestamps={len(shared)} exact_matches={matches}/{len(shared)}")
    print("Interpretation: repeated SIP-only exact matches across symbols/dates support SIP provenance; this cannot conclusively prove provenance without the original request logs.")


if __name__ == "__main__":
    main()
