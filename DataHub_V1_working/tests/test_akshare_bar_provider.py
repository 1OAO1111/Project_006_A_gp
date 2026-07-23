from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pandas as pd
import pytest

from src.providers.akshare_bar_provider import (
    AKSHARE_BAR_PROVIDER_SOURCE,
    AkShareBarProvider,
    AkShareBarProviderError,
    AkShareBarSchemaError,
    AkShareClientUnavailableError,
    AkShareQueryError,
    AkShareUnsupportedSymbolError,
)
from src.providers.bars_base import (
    BAR_OUTPUT_COLUMNS,
    BarRequest,
    UnsupportedBarFrequencyError,
)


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
        self.minute_calls = []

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

    def stock_zh_a_hist_min_em(
        self,
        *,
        symbol,
        start_date,
        end_date,
        period,
        adjust="",
    ):
        self.minute_calls.append(
            {
                "symbol": symbol,
                "start_date": start_date,
                "end_date": end_date,
                "period": period,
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


def make_akshare_minute_df():
    return pd.DataFrame(
        [
            {
                "时间": "2026-07-17 09:31:00",
                "开盘": 10.00,
                "最高": 10.10,
                "最低": 9.98,
                "收盘": 10.05,
                "成交量": 12,
                "成交额": 12060.0,
            },
            {
                "时间": "2026-07-17 09:32:00",
                "开盘": 10.05,
                "最高": 10.12,
                "最低": 10.02,
                "收盘": 10.10,
                "成交量": 13,
                "成交额": 13130.0,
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


def test_unsupported_frequency_raises():
    client = FakeAkShareClient(dataframe=make_akshare_df())
    provider = AkShareBarProvider(client=client)

    request = BarRequest(
        symbol="000001.SZ",
        frequency="5m",
        start="2024-01-01",
        end="2024-01-31",
    )

    with pytest.raises(UnsupportedBarFrequencyError):
        provider.get_bars(request)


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

    with pytest.raises(AkShareQueryError):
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
    assert provider.supports_frequency("1min") is True
    assert provider.supports_frequency("minute") is True
    assert provider.supports_frequency("5m") is False


def test_to_akshare_symbol_various_formats():
    client = FakeAkShareClient(dataframe=make_akshare_df())
    provider = AkShareBarProvider(client=client)

    assert provider._to_akshare_symbol("000001.SZ") == "000001"
    assert provider._to_akshare_symbol("600519.SH") == "600519"
    assert provider._to_akshare_symbol("000001") == "000001"
    assert provider._to_akshare_symbol("sz.000001") == "000001"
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


def test_one_minute_bars_use_hist_min_em():
    client = FakeAkShareClient(
        dataframe=make_akshare_minute_df()
    )
    provider = AkShareBarProvider(
        client=client
    )

    request = BarRequest(
        symbol="000001.SZ",
        frequency="1m",
        start="2026-07-17 09:31:00",
        end="2026-07-17 09:32:00",
        adjust=None,
    )

    df = provider.get_bars(request)

    assert list(df.columns) == BAR_OUTPUT_COLUMNS
    assert len(df) == 2

    assert client.minute_calls == [
        {
            "symbol": "000001",
            "start_date":
                "2026-07-17 09:31:00",
            "end_date":
                "2026-07-17 09:32:00",
            "period": "1",
            "adjust": "",
        }
    ]

    assert df["volume"].tolist() == [
        1200,
        1300,
    ]

    assert df["source"].unique().tolist() == [
        "akshare"
    ]


def test_one_minute_bars_reject_adjustment():
    client = FakeAkShareClient(
        dataframe=make_akshare_minute_df()
    )
    provider = AkShareBarProvider(
        client=client
    )

    request = BarRequest(
        symbol="000001.SZ",
        frequency="1m",
        start="2026-07-17 09:31:00",
        end="2026-07-17 09:32:00",
        adjust="qfq",
    )

    with pytest.raises(
        AkShareBarProviderError
    ):
        provider.get_bars(request)

    assert client.minute_calls == []


def test_one_minute_invalid_open_is_rejected():
    raw = make_akshare_minute_df()
    raw.loc[0, "开盘"] = 0

    provider = AkShareBarProvider(
        client=FakeAkShareClient(
            dataframe=raw
        )
    )

    request = BarRequest(
        symbol="000001.SZ",
        frequency="1m",
        start="2026-07-17 09:31:00",
        end="2026-07-17 09:32:00",
    )

    with pytest.raises(
        AkShareBarSchemaError
    ):
        provider.get_bars(request)


def test_one_minute_date_only_end_uses_end_of_day():
    client = FakeAkShareClient(
        dataframe=make_akshare_minute_df()
    )
    provider = AkShareBarProvider(
        client=client
    )

    request = BarRequest(
        symbol="000001.SZ",
        frequency="1m",
        start="2026-07-17",
        end="2026-07-17",
    )

    provider.get_bars(request)

    assert (
        client.minute_calls[0]["start_date"]
        == "2026-07-17 00:00:00"
    )
    assert (
        client.minute_calls[0]["end_date"]
        == "2026-07-17 23:59:59"
    )
