# tests/test_bar_provider_contract.py
from __future__ import annotations

import pandas as pd
import pytest

from src.providers.bars_base import (
    BAR_OUTPUT_COLUMNS,
    BarProvider,
    BarRequest,
    BarSchemaError,
    UnsupportedBarFrequencyError,
)
from tests.helpers.bar_schema_assertions import (
    assert_bar_frame_contract,
    assert_bar_output_columns,
)


class DummyBarProvider(BarProvider):
    name = "dummy"
    supported_frequencies = {"1d", "1w", "1mo"}

    def _get_bars(self, request: BarRequest) -> pd.DataFrame:
        return pd.DataFrame(
            [
                {
                    "symbol": request.symbol,
                    "datetime": "2024-01-03",
                    "open": "11.0",
                    "high": "12.0",
                    "low": "10.5",
                    "close": "11.5",
                    "volume": "2000",
                },
                {
                    "symbol": request.symbol,
                    "datetime": "2024-01-02",
                    "open": "10.0",
                    "high": "11.0",
                    "low": "9.5",
                    "close": "10.5",
                    "volume": "1000",
                },
                {
                    "symbol": request.symbol,
                    "datetime": "2024-01-02",
                    "open": "10.1",
                    "high": "11.1",
                    "low": "9.6",
                    "close": "10.6",
                    "volume": "1001",
                },
                {
                    "symbol": request.symbol,
                    "datetime": "2024-02-01",
                    "open": "99",
                    "high": "99",
                    "low": "99",
                    "close": "99",
                    "volume": "99",
                },
            ]
        )


class BadSchemaProvider(BarProvider):
    name = "bad_schema"
    supported_frequencies = {"1d"}

    def _get_bars(self, request: BarRequest) -> pd.DataFrame:
        return pd.DataFrame(
            [
                {
                    "symbol": request.symbol,
                    "datetime": "2024-01-02",
                    "open": 10,
                    "low": 9,
                    "close": 10,
                    "volume": 1000,
                }
            ]
        )


class BadDatetimeProvider(BarProvider):
    name = "bad_datetime"
    supported_frequencies = {"1d"}

    def _get_bars(self, request: BarRequest) -> pd.DataFrame:
        return pd.DataFrame(
            [
                {
                    "symbol": request.symbol,
                    "datetime": "not-a-date",
                    "open": 10,
                    "high": 11,
                    "low": 9,
                    "close": 10,
                    "volume": 1000,
                }
            ]
        )


def test_provider_supports_frequency() -> None:
    provider = DummyBarProvider()

    assert provider.supports("1d") is True
    assert provider.supports("1D") is True
    assert provider.supports("5m") is False


def test_provider_rejects_unsupported_frequency() -> None:
    provider = DummyBarProvider()

    with pytest.raises(UnsupportedBarFrequencyError):
        provider.get_bars(
            symbol="000001.SZ",
            frequency="5m",
            start="2024-01-01",
            end="2024-01-31",
        )


def test_bar_request_normalizes_symbol_and_frequency() -> None:
    request = BarRequest(
        symbol=" 000001.sz ",
        frequency=" 1D ",
        start="2024-01-01",
        end="2024-01-31",
    )

    assert request.symbol == "000001.SZ"
    assert request.frequency == "1d"
    assert request.start == pd.Timestamp("2024-01-01")
    assert request.end == pd.Timestamp("2024-01-31")


def test_bar_request_rejects_invalid_range() -> None:
    with pytest.raises(ValueError):
        BarRequest(
            symbol="000001.SZ",
            frequency="1d",
            start="2024-02-01",
            end="2024-01-01",
        )


def test_provider_returns_standard_columns() -> None:
    provider = DummyBarProvider()

    df = provider.get_bars(
        symbol="000001.SZ",
        frequency="1d",
        start="2024-01-01",
        end="2024-01-31",
    )

    assert_bar_output_columns(df)


def test_provider_normalizes_result() -> None:
    provider = DummyBarProvider()

    df = provider.get_bars(
        symbol="000001.SZ",
        frequency="1d",
        start="2024-01-01",
        end="2024-01-31",
    )

    assert_bar_frame_contract(df, expected_source="dummy")

    assert len(df) == 2
    assert df["datetime"].tolist() == [
        pd.Timestamp("2024-01-02"),
        pd.Timestamp("2024-01-03"),
    ]
    assert df["symbol"].tolist() == ["000001.SZ", "000001.SZ"]
    assert df["source"].tolist() == ["dummy", "dummy"]

    row = df[df["datetime"] == pd.Timestamp("2024-01-02")].iloc[0]
    assert row["open"] == 10.1
    assert row["volume"] == 1001


def test_missing_required_columns_raise_schema_error() -> None:
    provider = BadSchemaProvider()

    with pytest.raises(BarSchemaError):
        provider.get_bars(
            symbol="000001.SZ",
            frequency="1d",
            start="2024-01-01",
            end="2024-01-31",
        )


def test_invalid_datetime_raises_schema_error() -> None:
    provider = BadDatetimeProvider()

    with pytest.raises(BarSchemaError):
        provider.get_bars(
            symbol="000001.SZ",
            frequency="1d",
            start="2024-01-01",
            end="2024-01-31",
        )
