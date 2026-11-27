"""Download the optional Hugging Face archive used by QuantEdge.

Usage: python scripts/download_huggingface_market_data.py ../market_data
"""
import sys
from pathlib import Path

from huggingface_hub import snapshot_download


def main() -> None:
    destination = Path(sys.argv[1] if len(sys.argv) > 1 else "./market_data")
    snapshot_download(
        repo_id="CryptoSpartan/stocks_bars_1m",
        repo_type="dataset",
        local_dir=str(destination),
    )
    print(f"Downloaded market data to {destination.resolve()}")


if __name__ == "__main__":
    main()
