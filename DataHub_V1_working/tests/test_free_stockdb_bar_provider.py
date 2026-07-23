"""Tests for FreeStockDB bar provider."""

from __future__ import annotations

import os

import pandas as pd
import pytest
import requests

from src.providers.free_stockdb_bar_provider import (
    FREE_STOCKDB_SOURCE,
    FreeStockDBBarProvider,
    FreeStockDBBarProviderError,
    FreeStockDBQueryError,
    FreeStockDBResponseError,
    FreeStockDBSchemaError,
    FreeStockDBUnavailableError,
)
from src.providers.bars_base import (
    BAR_OUTPUT_COLUMNS,
    BarRequest,
    UnsupportedBarFrequencyError,
)


class FakeResponse:
    def __init__(self, json_data=None, text="", status_code=200):
        self._json_data = json_data
        self.text = text
        self.status_code = status_code

    def json(self):
        if self._json_data is not None:
            return self._json_data
        raise ValueError("Not JSON")

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.exceptions.HTTPError(f"HTTP {self.status_code}")


class FakeSession:
    def __init__(self, response=None):
        self.response = response
        self.calls = []

    def get(self, url, params=None, timeout=None):
        self.calls.append({"url": url, "params": params, "timeout": timeout})
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


def make_valid_record():
    return {
        "date": 20260717093100,
        "code": "000001",
        "open": 10.0,
        "high": 10.1,
        "low": 9.9,
        "close": 10.05,
        "volume": 1200,
        "amount": 12060.0,
    }


def make_request(symbol="000001.SZ", frequency="1m", start="2026-07-17", end="2026-07-17"):
    return BarRequest(
        symbol=symbol,
        frequency=frequency,
        start=start,
        end=end,
        adjust=None,
    )


def test_normal_object_list_parsing():
    client = FakeSession(response=FakeResponse(json_data=[make_valid_record()]))
    provider = FreeStockDBBarProvider(session=client)
    df = provider.get_bars(make_request())
    assert list(df.columns) == BAR_OUTPUT_COLUMNS
    assert len(df) == 1
    assert df.iloc[0]["symbol"] == "000001.SZ"
    assert df.iloc[0]["source"] == "free_stockdb"


def test_top_level_data_wrapper():
    client = FakeSession(response=FakeResponse(json_data={"data": [make_valid_record()]}))
    provider = FreeStockDBBarProvider(session=client)
    df = provider.get_bars(make_request())
    assert len(df) == 1


def test_key_value_pair_structure():
    raw = [["minute_k:000001:20260717093100", make_valid_record()]]
    client = FakeSession(response=FakeResponse(json_data=raw))
    provider = FreeStockDBBarProvider(session=client)
    df = provider.get_bars(make_request())
    assert len(df) == 1


def test_extract_datetime_from_key():
    raw = [[
        "minute_k:000001:20260717093100",
        {"code": "000001", "open": 10.0, "high": 10.1, "low": 9.9,
         "close": 10.05, "volume": 1200, "amount": 12060.0},
    ]]
    client = FakeSession(response=FakeResponse(json_data=raw))
    provider = FreeStockDBBarProvider(session=client)
    df = provider.get_bars(make_request())
    assert len(df) == 1
    assert str(df.iloc[0]["datetime"]) == "2026-07-17 09:31:00"


def test_request_params_correct():
    client = FakeSession(response=FakeResponse(json_data=[]))
    provider = FreeStockDBBarProvider(session=client)
    request = make_request()
    provider.get_bars(request)
    assert len(client.calls) == 1
    call = client.calls[0]
    assert call["params"]["cmd"] == "vals"
    assert call["params"]["t"] == "分钟k"
    assert call["params"]["k1"] == "key:000001"
    assert call["params"]["k2"] == "fwd:20260717000000,20260717235959"


def test_default_base_url(monkeypatch):
    monkeypatch.delenv("FREE_STOCKDB_BASE_URL", raising=False)
    provider = FreeStockDBBarProvider(session=FakeSession(response=FakeResponse(json_data=[])))
    assert provider._base_url == "http://127.0.0.1:7899"


def test_env_base_url(monkeypatch):
    monkeypatch.setenv("FREE_STOCKDB_BASE_URL", "http://localhost:8888/")
    provider = FreeStockDBBarProvider(session=FakeSession(response=FakeResponse(json_data=[])))
    assert provider._base_url == "http://localhost:8888"


def test_source_is_free_stockdb():
    client = FakeSession(response=FakeResponse(json_data=[make_valid_record()]))
    provider = FreeStockDBBarProvider(session=client)
    df = provider.get_bars(make_request())
    assert df["source"].iloc[0] == "free_stockdb"


def test_request_symbol_preserved():
    client = FakeSession(response=FakeResponse(json_data=[make_valid_record()]))
    provider = FreeStockDBBarProvider(session=client)
    df = provider.get_bars(make_request(symbol="600519.SH"))
    assert df.iloc[0]["symbol"] == "600519.SH"


def test_date_only_end_uses_end_of_day():
    client = FakeSession(response=FakeResponse(json_data=[]))
    provider = FreeStockDBBarProvider(session=client)
    request = make_request(start="2026-07-17", end="2026-07-17")
    provider.get_bars(request)
    assert client.calls[0]["params"]["k2"] == "fwd:20260717000000,20260717235959"


def test_14_digit_date_not_nanoseconds():
    client = FakeSession(response=FakeResponse(json_data=[make_valid_record()]))
    provider = FreeStockDBBarProvider(session=client)
    df = provider.get_bars(make_request())
    assert str(df.iloc[0]["datetime"]) == "2026-07-17 09:31:00"


def test_empty_list_returns_empty_dataframe():
    client = FakeSession(response=FakeResponse(json_data=[]))
    provider = FreeStockDBBarProvider(session=client)
    df = provider.get_bars(make_request())
    assert df.empty
    assert list(df.columns) == BAR_OUTPUT_COLUMNS


def test_non_json_returns_response_error():
    client = FakeSession(response=FakeResponse(text="not json", status_code=200))
    provider = FreeStockDBBarProvider(session=client)
    with pytest.raises(FreeStockDBResponseError):
        provider.get_bars(make_request())


def test_html_string_returns_response_error():
    client = FakeSession(response=FakeResponse(text="<html>error</html>", status_code=200))
    provider = FreeStockDBBarProvider(session=client)
    with pytest.raises(FreeStockDBResponseError):
        provider.get_bars(make_request())


def test_connection_error_returns_unavailable():
    client = FakeSession(response=requests.exceptions.ConnectionError("Connection refused"))
    provider = FreeStockDBBarProvider(session=client)
    with pytest.raises(FreeStockDBUnavailableError):
        provider.get_bars(make_request())


def test_timeout_returns_unavailable():
    client = FakeSession(response=requests.exceptions.Timeout("Read timed out"))
    provider = FreeStockDBBarProvider(session=client)
    with pytest.raises(FreeStockDBUnavailableError):
        provider.get_bars(make_request())


def test_http_500_returns_query_error():
    client = FakeSession(response=FakeResponse(status_code=500))
    provider = FreeStockDBBarProvider(session=client)
    with pytest.raises(FreeStockDBQueryError):
        provider.get_bars(make_request())


def test_missing_close_returns_schema_error():
    record = make_valid_record()
    del record["close"]
    client = FakeSession(response=FakeResponse(json_data=[record]))
    provider = FreeStockDBBarProvider(session=client)
    with pytest.raises(FreeStockDBSchemaError):
        provider.get_bars(make_request())


def test_open_less_than_zero_returns_schema_error():
    record = make_valid_record()
    record["open"] = -1.0
    client = FakeSession(response=FakeResponse(json_data=[record]))
    provider = FreeStockDBBarProvider(session=client)
    with pytest.raises(FreeStockDBSchemaError):
        provider.get_bars(make_request())


def test_ohlc_relationship_invalid_returns_schema_error():
    record = make_valid_record()
    record["high"] = 9.0
    client = FakeSession(response=FakeResponse(json_data=[record]))
    provider = FreeStockDBBarProvider(session=client)
    with pytest.raises(FreeStockDBSchemaError):
        provider.get_bars(make_request())


def test_duplicate_datetime_returns_schema_error():
    client = FakeSession(response=FakeResponse(json_data=[
        make_valid_record(),
        {"date": 20260717093100, "code": "000001", "open": 10.1,
         "high": 10.2, "low": 9.8, "close": 10.15,
         "volume": 1300, "amount": 13130.0},
    ]))
    provider = FreeStockDBBarProvider(session=client)
    with pytest.raises(FreeStockDBSchemaError):
        provider.get_bars(make_request())


def test_qfq_rejected():
    client = FakeSession(response=FakeResponse(json_data=[]))
    provider = FreeStockDBBarProvider(session=client)
    request = BarRequest(
        symbol="000001.SZ", frequency="1m",
        start="2026-07-17", end="2026-07-17", adjust="qfq",
    )
    with pytest.raises(FreeStockDBBarProviderError):
        provider.get_bars(request)


def test_5m_not_supported():
    client = FakeSession(response=FakeResponse(json_data=[]))
    provider = FreeStockDBBarProvider(session=client)
    request = BarRequest(
        symbol="000001.SZ", frequency="5m",
        start="2026-07-17", end="2026-07-17",
    )
    with pytest.raises(UnsupportedBarFrequencyError):
        provider.get_bars(request)


def test_volume_multiplier_100():
    client = FakeSession(response=FakeResponse(json_data=[{
        **make_valid_record(), "volume": 12,
    }]))
    provider = FreeStockDBBarProvider(session=client, volume_multiplier=100)
    df = provider.get_bars(make_request())
    assert df.iloc[0]["volume"] == 1200


def test_default_volume_multiplier():
    client = FakeSession(response=FakeResponse(json_data=[make_valid_record()]))
    provider = FreeStockDBBarProvider(session=client)
    df = provider.get_bars(make_request())
    assert df.iloc[0]["volume"] == 1200


def test_symbol_normalization_variants():
    client = FakeSession(response=FakeResponse(json_data=[]))
    provider = FreeStockDBBarProvider(session=client)
    for symbol in ["000001.SZ", "SZ.000001", "sz000001", "000001"]:
        provider.get_bars(make_request(symbol=symbol))
        assert client.calls[-1]["params"]["k1"] == "key:000001"


def test_invalid_symbol_raises():
    client = FakeSession(response=FakeResponse(json_data=[]))
    provider = FreeStockDBBarProvider(session=client)
    with pytest.raises(FreeStockDBBarProviderError):
        provider.get_bars(make_request(symbol="INVALID"))


def test_start_after_end_raises():
    client = FakeSession(response=FakeResponse(json_data=[]))
    provider = FreeStockDBBarProvider(session=client)
    request = BarRequest(
        symbol="000001.SZ", frequency="1m",
        start="2026-07-17", end="2026-07-17",
    )
    object.__setattr__(request, "start", pd.Timestamp("2026-07-18"))
    with pytest.raises(FreeStockDBBarProviderError):
        provider.get_bars(request)


def test_none_start_raises():
    client = FakeSession(response=FakeResponse(json_data=[]))
    provider = FreeStockDBBarProvider(session=client)
    request = BarRequest(
        symbol="000001.SZ", frequency="1m",
        start="2026-07-17", end="2026-07-17",
    )
    object.__setattr__(request, "start", None)
    with pytest.raises(FreeStockDBBarProviderError):
        provider.get_bars(request)


def test_env_volume_multiplier(monkeypatch):
    monkeypatch.setenv("FREE_STOCKDB_VOLUME_MULTIPLIER", "2.0")
    provider = FreeStockDBBarProvider(session=FakeSession(response=FakeResponse(json_data=[])))
    assert provider.volume_multiplier == 2.0


def test_invalid_volume_multiplier_raises():
    with pytest.raises(ValueError):
        FreeStockDBBarProvider(
            session=FakeSession(response=FakeResponse(json_data=[])),
            volume_multiplier=-1,
        )


def test_invalid_timeout_raises():
    with pytest.raises(ValueError):
        FreeStockDBBarProvider(
            session=FakeSession(response=FakeResponse(json_data=[])),
            timeout_seconds=0,
        )


def test_chinese_column_names():
    client = FakeSession(response=FakeResponse(json_data=[{
        "时间": "2026-07-17 09:31:00",
        "开盘": 10.0, "最高": 10.1, "最低": 9.9,
        "收盘": 10.05, "成交量": 1200, "成交额": 12060.0,
    }]))
    provider = FreeStockDBBarProvider(session=client)
    df = provider.get_bars(make_request())
    assert len(df) == 1
    assert str(df.iloc[0]["datetime"]) == "2026-07-17 09:31:00"


def test_string_date_format():
    client = FakeSession(response=FakeResponse(json_data=[{
        "date": "20260717093100", "open": 10.0, "high": 10.1, "low": 9.9,
        "close": 10.05, "volume": 1200, "amount": 12060.0,
    }]))
    provider = FreeStockDBBarProvider(session=client)
    df = provider.get_bars(make_request())
    assert str(df.iloc[0]["datetime"]) == "2026-07-17 09:31:00"


def test_string_datetime_format():
    client = FakeSession(response=FakeResponse(json_data=[{
        "date": "2026-07-17 09:31:00", "open": 10.0, "high": 10.1, "low": 9.9,
        "close": 10.05, "volume": 1200, "amount": 12060.0,
    }]))
    provider = FreeStockDBBarProvider(session=client)
    df = provider.get_bars(make_request())
    assert str(df.iloc[0]["datetime"]) == "2026-07-17 09:31:00"


def test_amount_optional():
    client = FakeSession(response=FakeResponse(json_data=[{
        "date": 20260717093100, "open": 10.0, "high": 10.1, "low": 9.9,
        "close": 10.05, "volume": 1200,
    }]))
    provider = FreeStockDBBarProvider(session=client)
    df = provider.get_bars(make_request())
    assert len(df) == 1
    assert pd.isna(df.iloc[0]["amount"])


def test_negative_volume_raises():
    record = make_valid_record()
    record["volume"] = -1
    client = FakeSession(response=FakeResponse(json_data=[record]))
    provider = FreeStockDBBarProvider(session=client)
    with pytest.raises(FreeStockDBSchemaError):
        provider.get_bars(make_request())


def test_negative_amount_raises():
    record = make_valid_record()
    record["amount"] = -1
    client = FakeSession(response=FakeResponse(json_data=[record]))
    provider = FreeStockDBBarProvider(session=client)
    with pytest.raises(FreeStockDBSchemaError):
        provider.get_bars(make_request())


def test_high_less_than_low_raises():
    record = make_valid_record()
    record["high"] = 9.0
    record["low"] = 10.1
    client = FakeSession(response=FakeResponse(json_data=[record]))
    provider = FreeStockDBBarProvider(session=client)
    with pytest.raises(FreeStockDBSchemaError):
        provider.get_bars(make_request())


def test_low_greater_than_open_raises():
    record = make_valid_record()
    record["low"] = 10.2
    client = FakeSession(response=FakeResponse(json_data=[record]))
    provider = FreeStockDBBarProvider(session=client)
    with pytest.raises(FreeStockDBSchemaError):
        provider.get_bars(make_request())


def test_open_equal_high_and_low():
    record = make_valid_record()
    record["open"] = 10.0; record["high"] = 10.0; record["low"] = 10.0; record["close"] = 10.0
    client = FakeSession(response=FakeResponse(json_data=[record]))
    provider = FreeStockDBBarProvider(session=client)
    df = provider.get_bars(make_request())
    assert len(df) == 1


def test_multiple_rows_sorted():
    client = FakeSession(response=FakeResponse(json_data=[
        {"date": 20260717093200, "open": 10.1, "high": 10.2, "low": 10.0,
         "close": 10.15, "volume": 1300, "amount": 13130.0},
        {"date": 20260717093100, "open": 10.0, "high": 10.1, "low": 9.9,
         "close": 10.05, "volume": 1200, "amount": 12060.0},
    ]))
    provider = FreeStockDBBarProvider(session=client)
    df = provider.get_bars(make_request())
    assert len(df) == 2
    assert df.iloc[0]["datetime"] < df.iloc[1]["datetime"]
