from __future__ import annotations

from dataclasses import dataclass

import pandas as pd
import pytest

from src.providers.akshare_bar_provider import (
    AKSHARE_BAR_PROVIDER_SOURCE,
    AkShareBarProvider,
    AkShareBarProviderError,
    AkShareClientUnavailableError,
    AkShareUnsupportedSymbolError,
)
from src.providers.bars_base import BAR_OUTPUT_COLUMNS, BarRequest


@dataclass
class FakeBarRequest:
    symbol: str
    frequency: str
    start: object | None = None
    end: object | None = None
    source: str = "akshare"
    adjust: object | None = None


class FakeAkShareClient:
    def __init__(self, dataframe=None, error: Exception | None = None):
        self.dataframe = dataframe
        self.error = error
        self.calls = []

    def stock_zh_a_hist(
        self,
        *,
        symbol,
        period,
        start_date,
        end_date,
        adjust="",
    ):
        self.calls.append(
            {
                "symbol": symbol,
                "period": period,
                "start_date": start_date,
                "end_date": end_date,
                "adjust": adjust,
            }
        )

        if self.error is not None:
            raise self.error

        return self.dataframe


def make_akshare_df():
    return pd.DataFrame(
        [
            {
                "日期": "2024-01-02",
                "开盘": 10.0,
                "收盘": 10.5,
                "最高": 11.0,
                "最低": 9.8,
                "成交量": 1000,
                "成交额": 10000,
            },
            {
                "日期": "2024-01-03",
                "开盘": 10.5,
                "收盘": 11.0,
                "最高": 11.2,
                "最低": 10.2,
                "成交量": 2000,
                "成交额": 22000,
            },
        ]
    )


def test_daily_bars_are_normalized_to_bar_schema():
    client = FakeAkShareClient(dataframe=make_akshare_df())
    provider = AkShareBarProvider(client=client)

    request = BarRequest(
        symbol="000001.SZ",
        frequency="1d",
        start="2024-01-01",
        end="2024-01-31",
    )

    df = provider.get_bars(request)

    assert list(df.columns) == BAR_OUTPUT_COLUMNS

    assert len(df) == 2
    assert df["symbol"].unique().tolist() == ["000001.SZ"]
    assert df["source"].unique().tolist() == [AKSHARE_BAR_PROVIDER_SOURCE]
    assert pd.api.types.is_datetime64_any_dtype(df["datetime"])

    assert client.calls == [
        {
            "symbol": "000001",
            "period": "daily",
            "start_date": "20240101",
            "end_date": "20240131",
            "adjust": "",
        }
    ]


def test_weekly_bars_use_weekly_period():
    client = FakeAkShareClient(dataframe=make_akshare_df())
    provider = AkShareBarProvider(client=client)

    request = BarRequest(
        symbol="600519.SH",
        frequency="1w",
        start="2024-01-01",
        end="2024-01-31",
    )

    provider.get_bars(request)

    assert client.calls[0]["period"] == "weekly"
    assert client.calls[0]["symbol"] == "600519"


def test_monthly_bars_use_monthly_period():
    client = FakeAkShareClient(dataframe=make_akshare_df())
    provider = AkShareBarProvider(client=client)

    request = BarRequest(
        symbol="000001.SZ",
        frequency="1mo",
        start="2024-01-01",
        end="2024-03-31",
    )

    provider.get_bars(request)

    assert client.calls[0]["period"] == "monthly"


def test_unknown_frequency_is_rejected_by_request_contract():
    client = FakeAkShareClient(dataframe=make_akshare_df())
    provider = AkShareBarProvider(client=client)

    assert provider.supports_frequency("2m") is False

    with pytest.raises(ValueError, match="Unsupported freq"):
        provider.get_bars(
            symbol="000001.SZ",
            frequency="2m",
            start="2024-01-01",
            end="2024-01-31",
        )


def test_empty_response_returns_empty_dataframe():
    client = FakeAkShareClient(dataframe=pd.DataFrame())
    provider = AkShareBarProvider(client=client)

    request = BarRequest(
        symbol="000001.SZ",
        frequency="1d",
        start="2024-01-01",
        end="2024-01-31",
    )

    df = provider.get_bars(request)
    assert df.empty


def test_query_error_is_wrapped():
    client = FakeAkShareClient(error=RuntimeError("network down"))
    provider = AkShareBarProvider(client=client)

    request = BarRequest(
        symbol="000001.SZ",
        frequency="1d",
        start="2024-01-01",
        end="2024-01-31",
    )

    # Per provider contract: raw SDK errors are translated to unified ProviderError types
    from src.providers.errors import ProviderConnectionError

    with pytest.raises(ProviderConnectionError):
        provider.get_bars(request)


def test_missing_client_method_raises():
    class BadClient:
        pass

    provider = AkShareBarProvider(client=BadClient())

    request = BarRequest(
        symbol="000001.SZ",
        frequency="1d",
        start="2024-01-01",
        end="2024-01-31",
    )

    with pytest.raises(AkShareClientUnavailableError):
        provider.get_bars(request)


def test_fetch_bars_alias_calls_get_bars():
    client = FakeAkShareClient(dataframe=make_akshare_df())
    provider = AkShareBarProvider(client=client)

    request = BarRequest(
        symbol="000001.SZ",
        frequency="1d",
        start="2024-01-01",
        end="2024-01-31",
    )

    result = provider.fetch_bars(request)

    assert len(result) == 2
    assert len(client.calls) == 1


def test_supports_frequency():
    client = FakeAkShareClient(dataframe=make_akshare_df())
    provider = AkShareBarProvider(client=client)

    assert provider.supports_frequency("1d") is True
    assert provider.supports_frequency("daily") is True
    assert provider.supports_frequency("1w") is True
    assert provider.supports_frequency("1mo") is True
    assert provider.supports_frequency("1m") is True
    assert provider.supports_frequency("5m") is True
    assert provider.supports_frequency("15min") is True


def test_to_akshare_symbol_various_formats():
    client = FakeAkShareClient(dataframe=make_akshare_df())
    provider = AkShareBarProvider(client=client)

    assert provider._to_akshare_symbol("000001.SZ") == "000001"
    assert provider._to_akshare_symbol("600519.SH") == "600519"
    assert provider._to_akshare_symbol("000001") == "000001"
    assert provider._to_akshare_symbol("000001.SZ") == "000001"
    assert provider._to_akshare_symbol("SH.600519") == "600519"


def test_normalize_frequency_aliases():
    client = FakeAkShareClient(dataframe=make_akshare_df())
    provider = AkShareBarProvider(client=client)

    assert provider._normalize_frequency("1d") == "1d"
    assert provider._normalize_frequency("daily") == "1d"
    assert provider._normalize_frequency("w") == "1w"
    assert provider._normalize_frequency("weekly") == "1w"
    assert provider._normalize_frequency("1mo") == "1mo"
    assert provider._normalize_frequency("monthly") == "1mo"
    assert provider._normalize_frequency("1min") == "1m"
    assert provider._normalize_frequency("5min") == "5m"


def test_normalize_adjust_values():
    client = FakeAkShareClient(dataframe=make_akshare_df())
    provider = AkShareBarProvider(client=client)

    assert provider._normalize_adjust(None) == ""
    assert provider._normalize_adjust("qfq") == "qfq"
    assert provider._normalize_adjust("front") == "qfq"
    assert provider._normalize_adjust("hfq") == "hfq"
    assert provider._normalize_adjust("back") == "hfq"
    assert provider._normalize_adjust("") == ""
    assert provider._normalize_adjust("raw") == ""


def test_invalid_adjust_raises():
    client = FakeAkShareClient(dataframe=make_akshare_df())
    provider = AkShareBarProvider(client=client)

    with pytest.raises(AkShareBarProviderError):
        provider._normalize_adjust("invalid")


def test_to_akshare_date_formats():
    client = FakeAkShareClient(dataframe=make_akshare_df())
    provider = AkShareBarProvider(client=client)

    assert provider._to_akshare_date("2024-01-01", default="19900101") == "20240101"
    assert provider._to_akshare_date("20240101", default="19900101") == "20240101"
    assert provider._to_akshare_date(pd.Timestamp("2024-01-01"), default="19900101") == "20240101"
    assert provider._to_akshare_date(None, default="19900101") == "19900101"


def test_unsupported_symbol_raises():
    client = FakeAkShareClient(dataframe=make_akshare_df())
    provider = AkShareBarProvider(client=client)

    with pytest.raises(AkShareUnsupportedSymbolError):
        provider._to_akshare_symbol("INVALID")


def test_column_mapping_with_english_columns():
    client = FakeAkShareClient(
        dataframe=pd.DataFrame([
            {
                "date": "2024-01-02",
                "open": 10.0,
                "high": 11.0,
                "low": 9.8,
                "close": 10.5,
                "volume": 1000,
                "amount": 10000,
            },
        ])
    )
    provider = AkShareBarProvider(client=client)

    request = BarRequest(
        symbol="000001.SZ",
        frequency="1d",
        start="2024-01-01",
        end="2024-01-31",
    )

    result = provider.get_bars(request)
    assert len(result) == 1
    assert result.iloc[0]["open"] == 10.0
    assert result.iloc[0]["close"] == 10.5


def test_source_attribute_is_set():
    client = FakeAkShareClient(dataframe=make_akshare_df())
    provider = AkShareBarProvider(client=client)

    assert provider.source == "akshare"
    assert provider.name == "akshare"
