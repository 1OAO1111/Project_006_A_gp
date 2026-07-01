# tests/test_baostock_bar_provider_online_integration.py
from __future__ import annotations

import importlib.util
import os

import pandas as pd
import pytest

from src.providers.baostock_bar_provider import (
    BaoStockBarProvider,
    BaoStockBarProviderError,
)


RUN_ONLINE = os.getenv("DATAHUB_RUN_BAOSTOCK_ONLINE") == "1"
BAOSTOCK_AVAILABLE = importlib.util.find_spec("baostock") is not None

pytestmark = [
    pytest.mark.slow_integration,
    pytest.mark.skipif(
        not RUN_ONLINE,
        reason="set DATAHUB_RUN_BAOSTOCK_ONLINE=1 to run BaoStock online tests",
    ),
    pytest.mark.skipif(
        not BAOSTOCK_AVAILABLE,
        reason="baostock package is not installed",
    ),
]


def _fetch_or_skip(
    provider: BaoStockBarProvider,
    *,
    symbol: str,
    frequency: str,
    start: str,
    end: str,
) -> pd.DataFrame:
    try:
        return provider.get_bars(
            symbol=symbol,
            frequency=frequency,
            start=start,
            end=end,
        )
    except BaoStockBarProviderError as exc:
        pytest.skip(f"BaoStock online service unavailable or query failed: {exc}")


def test_baostock_online_daily_smoke() -> None:
    provider = BaoStockBarProvider()

    df = _fetch_or_skip(
        provider,
        symbol="000001.SZ",
        frequency="1d",
        start="2024-01-02",
        end="2024-01-05",
    )

    assert not df.empty
    assert set(df["symbol"]) == {"000001.SZ"}
    assert set(df["source"]) == {"baostock"}

    assert pd.api.types.is_datetime64_any_dtype(df["datetime"])

    assert df["datetime"].min() >= pd.Timestamp("2024-01-02")
    assert df["datetime"].max() <= pd.Timestamp("2024-01-05")

    for column in ["open", "high", "low", "close", "volume", "amount"]:
        assert column in df.columns
        assert pd.api.types.is_numeric_dtype(df[column])


def test_baostock_online_weekly_smoke() -> None:
    provider = BaoStockBarProvider()

    df = _fetch_or_skip(
        provider,
        symbol="000001.SZ",
        frequency="1w",
        start="2024-01-01",
        end="2024-01-31",
    )

    assert not df.empty
    assert set(df["symbol"]) == {"000001.SZ"}
    assert set(df["source"]) == {"baostock"}
    assert pd.api.types.is_datetime64_any_dtype(df["datetime"])


def test_baostock_online_monthly_smoke() -> None:
    provider = BaoStockBarProvider()

    df = _fetch_or_skip(
        provider,
        symbol="000001.SZ",
        frequency="1mo",
        start="2024-01-01",
        end="2024-03-31",
    )

    assert not df.empty
    assert set(df["symbol"]) == {"000001.SZ"}
    assert set(df["source"]) == {"baostock"}
    assert pd.api.types.is_datetime64_any_dtype(df["datetime"])
