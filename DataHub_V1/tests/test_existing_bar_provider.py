# tests/test_existing_bar_provider.py
from __future__ import annotations

import pandas as pd
import pytest

from src.providers.existing_bar_provider import ExistingBarProvider
from src.providers.bars_base import UnsupportedBarFrequencyError


def fake_existing_fetcher(
    symbol: str,
    frequency: str,
    start,
    end,
    **kwargs,
) -> pd.DataFrame:
    assert symbol == "000001.SZ"
    assert frequency == "1d"
    assert "source" in kwargs
    assert kwargs["source"] == "auto"

    return pd.DataFrame(
        [
            {
                "datetime": "2024-01-03",
                "open": 11.0,
                "high": 12.0,
                "low": 10.5,
                "close": 11.5,
                "volume": 2000,
                "amount": 30000,
            },
            {
                "datetime": "2024-01-02",
                "open": 10.0,
                "high": 11.0,
                "low": 9.5,
                "close": 10.5,
                "volume": 1000,
                "amount": 20000,
            },
        ]
    )


def fake_existing_fetcher_with_date_column(
    symbol: str,
    frequency: str,
    start,
    end,
    **kwargs,
) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "date": "2024-01-02",
                "open": 10.0,
                "high": 11.0,
                "low": 9.5,
                "close": 10.5,
                "volume": 1000,
            }
        ]
    )


def fake_existing_fetcher_with_trade_date_column(
    symbol: str,
    frequency: str,
    start,
    end,
    **kwargs,
) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "trade_date": "2024-01-02",
                "open": 10.0,
                "high": 11.0,
                "low": 9.5,
                "close": 10.5,
                "volume": 1000,
            }
        ]
    )


def fake_existing_fetcher_with_datetime_index(
    symbol: str,
    frequency: str,
    start,
    end,
    **kwargs,
) -> pd.DataFrame:
    df = pd.DataFrame(
        [
            {
                "open": 10.0,
                "high": 11.0,
                "low": 9.5,
                "close": 10.5,
                "volume": 1000,
            }
        ],
        index=pd.DatetimeIndex(["2024-01-02"], name="datetime"),
    )
    return df


def test_existing_bar_provider_wraps_existing_fetcher() -> None:
    provider = ExistingBarProvider(
        fake_existing_fetcher,
        fetcher_kwargs={"source": "auto"},
    )

    df = provider.get_bars(
        symbol="000001.SZ",
        frequency="1d",
        start="2024-01-01",
        end="2024-01-31",
    )

    assert len(df) == 2
    assert df["symbol"].tolist() == ["000001.SZ", "000001.SZ"]
    assert df["datetime"].tolist() == [
        pd.Timestamp("2024-01-02"),
        pd.Timestamp("2024-01-03"),
    ]
    assert df["source"].tolist() == ["existing", "existing"]


def test_existing_bar_provider_supports_current_frequencies() -> None:
    provider = ExistingBarProvider(fake_existing_fetcher)

    assert provider.supports("5m") is True
    assert provider.supports("1d") is True
    assert provider.supports("1w") is True
    assert provider.supports("1mo") is True
    assert provider.supports("15m") is False


def test_existing_bar_provider_rejects_unsupported_frequency() -> None:
    provider = ExistingBarProvider(fake_existing_fetcher)

    with pytest.raises(UnsupportedBarFrequencyError):
        provider.get_bars(
            symbol="000001.SZ",
            frequency="15m",
            start="2024-01-01",
            end="2024-01-31",
        )


def test_existing_bar_provider_can_override_supported_frequencies() -> None:
    provider = ExistingBarProvider(
        fake_existing_fetcher,
        supported_frequencies={"1d", "15m", "30m"},
    )

    assert provider.supports("1d") is True
    assert provider.supports("15m") is True
    assert provider.supports("30m") is True
    assert provider.supports("1w") is False


def test_existing_bar_provider_handles_date_column() -> None:
    provider = ExistingBarProvider(fake_existing_fetcher_with_date_column)

    df = provider.get_bars(
        symbol="000001.SZ",
        frequency="1d",
        start="2024-01-01",
        end="2024-01-31",
    )

    assert len(df) == 1
    assert df.loc[0, "datetime"] == pd.Timestamp("2024-01-02")


def test_existing_bar_provider_handles_trade_date_column() -> None:
    provider = ExistingBarProvider(fake_existing_fetcher_with_trade_date_column)

    df = provider.get_bars(
        symbol="000001.SZ",
        frequency="1d",
        start="2024-01-01",
        end="2024-01-31",
    )

    assert len(df) == 1
    assert df.loc[0, "datetime"] == pd.Timestamp("2024-01-02")


def test_existing_bar_provider_handles_datetime_index() -> None:
    provider = ExistingBarProvider(fake_existing_fetcher_with_datetime_index)

    df = provider.get_bars(
        symbol="000001.SZ",
        frequency="1d",
        start="2024-01-01",
        end="2024-01-31",
    )

    assert len(df) == 1
    assert df.loc[0, "datetime"] == pd.Timestamp("2024-01-02")


def test_existing_bar_provider_name_can_be_overridden() -> None:
    provider = ExistingBarProvider(
        fake_existing_fetcher,
        name="legacy_datahub",
        fetcher_kwargs={"source": "auto"},
    )

    df = provider.get_bars(
        symbol="000001.SZ",
        frequency="1d",
        start="2024-01-01",
        end="2024-01-31",
    )

    assert df["source"].tolist() == ["legacy_datahub", "legacy_datahub"]
