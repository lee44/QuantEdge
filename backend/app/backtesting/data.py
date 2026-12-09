from __future__ import annotations

import csv
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from collections.abc import Iterable
from app.domain import Bar

REQUIRED_COLUMNS = {"timestamp", "symbol", "open", "high", "low", "close", "volume"}

def load_csv(path: str | Path) -> dict[str, list[Bar]]:
    """Load normalized OHLCV CSV and reject malformed or unsorted data."""
    with Path(path).open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames or not REQUIRED_COLUMNS.issubset(reader.fieldnames):
            raise ValueError(f"CSV must contain: {', '.join(sorted(REQUIRED_COLUMNS))}")
        rows: dict[str, list[Bar]] = {}
        for line, row in enumerate(reader, start=2):
            try:
                timestamp = datetime.fromisoformat(row["timestamp"].replace("Z", "+00:00"))
                if timestamp.tzinfo is None:
                    raise ValueError("timestamp must include timezone")
                symbol = row["symbol"].upper().strip()
                bar = Bar(symbol, timestamp.astimezone(UTC), Decimal(row["open"]), Decimal(row["high"]), Decimal(row["low"]), Decimal(row["close"]), int(row["volume"]), "HISTORICAL_CSV")
                if min(bar.open, bar.close) < bar.low or max(bar.open, bar.close) > bar.high or bar.volume < 0:
                    raise ValueError("invalid OHLCV range")
            except (KeyError, ValueError, TypeError) as exc:
                raise ValueError(f"invalid OHLCV row {line}: {exc}") from exc
            rows.setdefault(symbol, []).append(bar)
    for symbol, bars in rows.items():
        if any(left.timestamp >= right.timestamp for left, right in zip(bars, bars[1:], strict=False)):
            raise ValueError(f"bars for {symbol} must be strictly chronological")
    return rows

def validate_series(series: dict[str, Iterable[Bar]]) -> dict[str, tuple[Bar, ...]]:
    result = {symbol.upper(): tuple(bars) for symbol, bars in series.items()}
    if not result or any(not bars for bars in result.values()):
        raise ValueError("at least one non-empty symbol series is required")
    for symbol, bars in result.items():
        if any(bar.symbol != symbol for bar in bars):
            raise ValueError("bar symbol does not match series key")
        if any(left.timestamp >= right.timestamp for left, right in zip(bars, bars[1:], strict=False)):
            raise ValueError("bars must be chronological")
    return result
