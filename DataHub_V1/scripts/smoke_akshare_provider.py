from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.providers.akshare_bar_provider import AkShareBarProvider
from src.providers.bars_base import BarRequest


def main():
    provider = AkShareBarProvider()

    request = BarRequest(
        symbol="000001.SZ",
        frequency="1d",
        start="2024-01-01",
        end="2024-01-31",
    )

    df = provider.get_bars(request)

    print(df.head())
    print(df.tail())
    print("rows:", len(df))
    print("columns:", list(df.columns))
    print(df.dtypes)

    assert df is not None
    assert not df.empty
    assert len(df) > 0
    assert {"open", "high", "low", "close", "volume"}.issubset(df.columns)


if __name__ == "__main__":
    main()
