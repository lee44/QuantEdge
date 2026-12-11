"""Optional local reader for CryptoSpartan/stocks_bars_1m parquet data."""
from __future__ import annotations

from collections import defaultdict
from datetime import UTC, date, datetime, time
from decimal import Decimal
from pathlib import Path
from typing import cast

from app.domain import Bar, Quote
from app.market_data.simulation import SimulatedMarketData
from app.market_data.sessions import NEW_YORK, SESSION_CLOSE, SESSION_OPEN, is_completed_daily_bar


class HuggingFaceMarketData:
    """Use the downloaded Hugging Face archive for bars and simulation for quotes."""

    def __init__(self, root: str | Path, fallback: SimulatedMarketData) -> None:
        self.root = Path(root)
        self.fallback = fallback
        self._symbols: list[str] | None = None
        self._daily_cache: dict[tuple[str, int, date, bool], tuple[Bar, ...]] = {}

    def symbols(self) -> list[str]:
        if self._symbols is not None:
            return self._symbols
        symbols = set(self.fallback.symbols())
        try:
            import pyarrow.parquet as pq

            if self.root.exists():
                parquet = pq.ParquetFile(self.root)
                ticker_index = parquet.schema_arrow.get_field_index("ticker")
                for row_group in range(parquet.metadata.num_row_groups):
                    statistics = parquet.metadata.row_group(row_group).column(ticker_index).statistics
                    if statistics and statistics.has_min_max:
                        symbols.update((str(statistics.min).upper().strip(), str(statistics.max).upper().strip()))
        except (ImportError, OSError, ValueError, KeyError):
            # The deterministic symbols remain available when the optional
            # historical-data dependency or archive is unavailable.
            pass
        self._symbols = sorted(symbol for symbol in symbols if symbol)
        return self._symbols

    def get_quote(self, symbol: str) -> Quote:
        return self.fallback.get_quote(symbol)

    def get_bars(self, symbol: str, limit: int = 30) -> list[Bar]:
        normalized = symbol.upper().strip()
        try:
            import pyarrow.dataset as ds
        except ImportError as exc:
            raise RuntimeError("pyarrow is required for HUGGINGFACE_MARKET_DATA_PATH") from exc
        if not self.root.exists():
            raise FileNotFoundError(f"Historical data directory does not exist: {self.root}")
        dataset = ds.dataset(self.root, format="parquet")
        table = dataset.to_table(
            filter=ds.field("ticker") == normalized,
            columns=["timestamp", "open", "high", "low", "close", "volume", "ticker"],
        )
        rows = table.to_pylist()
        rows.sort(key=lambda row: row["timestamp"])
        if len(rows) < limit:
            raise ValueError(f"Only {len(rows)} historical bars available for {normalized}; need {limit}")
        return [
            Bar(
                symbol=normalized,
                timestamp=_utc(row["timestamp"]),
                open=Decimal(str(row["open"])),
                high=Decimal(str(row["high"])),
                low=Decimal(str(row["low"])),
                close=Decimal(str(row["close"])),
                volume=int(row["volume"]),
                source="HUGGINGFACE_ALPACA_ARCHIVE",
            )
            for row in rows[-limit:]
        ]

    def get_daily_bars(self, symbol: str, limit: int = 30) -> list[Bar]:
        """Aggregate archive minute bars into completed regular-session daily bars.

        Args:
            symbol: Equity ticker.
            limit: Number of completed sessions requested.

        Returns:
            Chronological completed daily OHLCV bars.
        """
        normalized = symbol.upper().strip()
        try:
            import pyarrow.dataset as ds
        except ImportError as exc:
            raise RuntimeError("pyarrow is required for HUGGINGFACE_MARKET_DATA_PATH") from exc
        if not self.root.exists():
            raise FileNotFoundError(f"Historical data directory does not exist: {self.root}")
        eastern_now = datetime.now(NEW_YORK)
        cache_key = (
            normalized,
            self.root.stat().st_mtime_ns,
            eastern_now.date(),
            eastern_now.time().replace(tzinfo=None) >= SESSION_CLOSE,
        )
        cached = self._daily_cache.get(cache_key)
        if cached is not None:
            if len(cached) < limit:
                raise ValueError(f"Only {len(cached)} completed daily bars available for {normalized}; need {limit}")
            return list(cached[-limit:])
        dataset = ds.dataset(self.root, format="parquet")
        scanner = dataset.scanner(
            filter=ds.field("ticker") == normalized,
            columns=["timestamp", "open", "high", "low", "close", "volume"],
            batch_size=100_000,
        )
        grouped: dict[date, list[dict[str, object]]] = defaultdict(list)
        for batch in scanner.to_batches():
            for row in batch.to_pylist():
                timestamp = _utc(cast(datetime, row["timestamp"])).astimezone(NEW_YORK)
                if not SESSION_OPEN <= timestamp.time().replace(tzinfo=None) < SESSION_CLOSE:
                    continue
                if not is_completed_daily_bar(timestamp, eastern_now):
                    continue
                grouped[timestamp.date()].append(row)
        bars: list[Bar] = []
        for session_day, session_rows in sorted(grouped.items()):
            session_rows.sort(key=lambda row: cast(datetime, row["timestamp"]))
            latest_minute = _utc(cast(datetime, session_rows[-1]["timestamp"])).astimezone(NEW_YORK)
            if latest_minute.date() != session_day or latest_minute.time().replace(tzinfo=None) < time(15, 59):
                continue
            bars.append(
                Bar(
                    symbol=normalized,
                    timestamp=datetime.combine(session_day, SESSION_CLOSE, NEW_YORK).astimezone(UTC),
                    open=Decimal(str(session_rows[0]["open"])),
                    high=max(Decimal(str(row["high"])) for row in session_rows),
                    low=min(Decimal(str(row["low"])) for row in session_rows),
                    close=Decimal(str(session_rows[-1]["close"])),
                    volume=sum(int(cast(int, row["volume"])) for row in session_rows),
                    source="HUGGINGFACE_ALPACA_ARCHIVE_DAILY",
                )
            )
        self._daily_cache[cache_key] = tuple(bars)
        if len(bars) < limit:
            raise ValueError(f"Only {len(bars)} completed daily bars available for {normalized}; need {limit}")
        return bars[-limit:]


def _utc(value: datetime) -> datetime:
    return (value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC))
