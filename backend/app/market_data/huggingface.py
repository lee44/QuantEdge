"""Optional local reader for CryptoSpartan/stocks_bars_1m parquet data."""
from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from app.domain import Bar, Quote
from app.market_data.simulation import SimulatedMarketData


class HuggingFaceMarketData:
    """Use the downloaded Hugging Face archive for bars and simulation for quotes."""

    def __init__(self, root: str | Path, fallback: SimulatedMarketData) -> None:
        self.root = Path(root)
        self.fallback = fallback
        self._symbols: list[str] | None = None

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


def _utc(value: datetime) -> datetime:
    return (value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC))
