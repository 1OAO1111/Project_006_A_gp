from __future__ import annotations

import pandas as pd

from src.providers.bars_base import BAR_OUTPUT_COLUMNS
from src.storage import StorageManager


def _make_valid_bar_df(source: str = "baostock") -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "symbol": "000001.SZ",
                "market": "sz",
                "datetime": "2024-01-02",
                "freq": "1d",
                "open": 10.0,
                "high": 11.0,
                "low": 9.5,
                "close": 10.5,
                "volume": 1000,
                "amount": 10000.0,
                "source": source,
                "adjust": "none",
            }
        ]
    )


def test_storage_save_and_readback_preserves_source(tmp_path):
    storage = StorageManager(
        processed_dir=tmp_path / "processed",
        raw_dir=tmp_path / "raw",
        duckdb_path=tmp_path / "duckdb" / "market.duckdb",
    )

    df = _make_valid_bar_df(source="baostock")
    storage.save_bars(df, layer="raw")

    read_back = storage.read_bars("000001.SZ", "1d", "2024-01-01", "2024-01-31", layer="raw")

    assert read_back is not None
    assert not read_back.empty

    # source column preserved with correct value
    assert "source" in read_back.columns
    sources = set(read_back["source"].dropna().astype(str))
    assert sources == {"baostock"}, f"Unexpected source values: {sources}"


def test_storage_save_and_readback_preserves_bar_output_columns(tmp_path):
    storage = StorageManager(
        processed_dir=tmp_path / "processed",
        raw_dir=tmp_path / "raw",
        duckdb_path=tmp_path / "duckdb" / "market.duckdb",
    )

    df = _make_valid_bar_df(source="akshare")
    storage.save_bars(df, layer="raw")

    read_back = storage.read_bars("000001.SZ", "1d", "2024-01-01", "2024-01-31", layer="raw")

    assert read_back is not None
    assert not read_back.empty

    # All BAR_OUTPUT_COLUMNS should be present in the read-back data
    for col in BAR_OUTPUT_COLUMNS:
        assert col in read_back.columns, f"Missing column: {col}"


def test_storage_readback_returns_core_data(tmp_path):
    storage = StorageManager(
        processed_dir=tmp_path / "processed",
        raw_dir=tmp_path / "raw",
        duckdb_path=tmp_path / "duckdb" / "market.duckdb",
    )

    original = _make_valid_bar_df(source="baostock")
    storage.save_bars(original, layer="raw")

    read_back = storage.read_bars("000001.SZ", "1d", "2024-01-01", "2024-01-31", layer="raw")

    # Core columns preserved (storage may reorder/dtype-change)
    core_cols = ["symbol", "open", "high", "low", "close", "volume", "amount", "source"]
    for col in core_cols:
        assert col in read_back.columns, f"Missing core column: {col}"

    assert read_back["symbol"].iloc[0] == "000001.SZ"
    assert read_back["source"].iloc[0] == "baostock"
    assert read_back["close"].iloc[0] == 10.5
