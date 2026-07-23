# tests/test_baostock_bar_provider.py
from __future__ import annotations

import pandas as pd
import pytest

from src.providers.baostock_bar_provider import (
    BaoStockBarProvider,
    BaoStockQueryError,
)


class FakeLoginResult:
    error_code = "0"
    error_msg = ""


class FakeQueryResult:
    def __init__(
        self,
        fields: list[str],
        rows: list[list[str]],
        *,
        error_code: str = "0",
        error_msg: str = "",
    ) -> None:
        self.fields = fields
        self.rows = rows
        self.error_code = error_code
        self.error_msg = error_msg
        self._index = -1

    def next(self) -> bool:
        self._index += 1
        return self._index < len(self.rows)

    def get_row_data(self) -> list[str]:
        return self.rows[self._index]


class FakeBaoStockClient:
    def __init__(self) -> None:
        self.login_called = 0
        self.logout_called = 0
        self.calls: list[dict[str, object]] = []

    def login(self) -> FakeLoginResult:
        self.login_called += 1
        return FakeLoginResult()

    def logout(self) -> None:
        self.logout_called += 1

    def query_history_k_data_plus(
        self,
        code: str,
        fields: str,
        *,
        start_date: str,
        end_date: str,
        frequency: str,
        adjustflag: str,
    ) -> FakeQueryResult:
        self.calls.append(
            {
                "code": code,
                "fields": fields,
                "start_date": start_date,
                "end_date": end_date,
                "frequency": frequency,
                "adjustflag": adjustflag,
            }
        )

        return FakeQueryResult(
            fields=[
                "date",
                "code",
                "open",
                "high",
                "low",
                "close",
                "volume",
                "amount",
            ],
            rows=[
                [
                    "2024-01-02",
                    "sz.000001",
                    "10.0",
                    "11.0",
                    "9.5",
                    "10.5",
                    "1000",
                    "20000",
                ],
                [
                    "2024-01-03",
                    "sz.000001",
                    "10.5",
                    "12.0",
                    "10.0",
                    "11.5",
                    "2000",
                    "30000",
                ],
            ],
        )


class FakeMinuteBaoStockClient(FakeBaoStockClient):
    def query_history_k_data_plus(
        self,
        code: str,
        fields: str,
        *,
        start_date: str,
        end_date: str,
        frequency: str,
        adjustflag: str,
    ) -> FakeQueryResult:
        self.calls.append(
            {
                "code": code,
                "fields": fields,
                "start_date": start_date,
                "end_date": end_date,
                "frequency": frequency,
                "adjustflag": adjustflag,
            }
        )

        return FakeQueryResult(
            fields=[
                "date",
                "time",
                "code",
                "open",
                "high",
                "low",
                "close",
                "volume",
                "amount",
            ],
            rows=[
                [
                    "2024-01-02",
                    "20240102093500000",
                    "sz.000001",
                    "10.0",
                    "11.0",
                    "9.5",
                    "10.5",
                    "1000",
                    "20000",
                ]
            ],
        )


class FakeFailingQueryClient(FakeBaoStockClient):
    def query_history_k_data_plus(
        self,
        code: str,
        fields: str,
        *,
        start_date: str,
        end_date: str,
        frequency: str,
        adjustflag: str,
    ) -> FakeQueryResult:
        return FakeQueryResult(
            fields=[],
            rows=[],
            error_code="1",
            error_msg="query failed",
        )


class FakeFailingLoginClient(FakeBaoStockClient):
    def login(self) -> object:
        class LoginResult:
            error_code = "1"
            error_msg = "login failed"

        self.login_called += 1
        return LoginResult()


def test_baostock_provider_fetches_daily_bars() -> None:
    client = FakeBaoStockClient()
    provider = BaoStockBarProvider(baostock_client=client)

    df = provider.get_bars(
        symbol="000001.SZ",
        frequency="1d",
        start="2024-01-01",
        end="2024-01-31",
    )

    assert len(df) == 2
    assert df["symbol"].tolist() == ["000001.SZ", "000001.SZ"]
    assert df["source"].tolist() == ["baostock", "baostock"]
    assert df["datetime"].tolist() == [
        pd.Timestamp("2024-01-02"),
        pd.Timestamp("2024-01-03"),
    ]

    assert df.loc[0, "open"] == 10.0
    assert df.loc[0, "high"] == 11.0
    assert df.loc[0, "low"] == 9.5
    assert df.loc[0, "close"] == 10.5
    assert df.loc[0, "volume"] == 1000
    assert df.loc[0, "amount"] == 20000

    assert client.login_called == 1
    assert client.logout_called == 1


def test_baostock_provider_calls_client_with_expected_daily_arguments() -> None:
    client = FakeBaoStockClient()
    provider = BaoStockBarProvider(baostock_client=client)

    provider.get_bars(
        symbol="000001.SZ",
        frequency="1d",
        start="2024-01-01",
        end="2024-01-31",
        adjust="qfq",
    )

    assert client.calls == [
        {
            "code": "sz.000001",
            "fields": "date,code,open,high,low,close,volume,amount",
            "start_date": "2024-01-01",
            "end_date": "2024-01-31",
            "frequency": "d",
            "adjustflag": "2",
        }
    ]


def test_baostock_provider_fetches_minute_bars() -> None:
    client = FakeMinuteBaoStockClient()
    provider = BaoStockBarProvider(baostock_client=client)

    df = provider.get_bars(
        symbol="000001.SZ",
        frequency="5m",
        start="2024-01-02",
        end="2024-01-02",
    )

    assert len(df) == 1
    assert df.loc[0, "datetime"] == pd.Timestamp("2024-01-02 09:35:00")
    assert df.loc[0, "source"] == "baostock"

    assert client.calls[0]["frequency"] == "5"
    assert client.calls[0]["fields"] == (
        "date,time,code,open,high,low,close,volume,amount"
    )


def test_baostock_provider_symbol_conversion() -> None:
    assert BaoStockBarProvider._to_baostock_symbol("000001.SZ") == "sz.000001"
    assert BaoStockBarProvider._to_baostock_symbol("600000.SH") == "sh.600000"
    assert BaoStockBarProvider._to_baostock_symbol("000001") == "sz.000001"
    assert BaoStockBarProvider._to_baostock_symbol("600000") == "sh.600000"
    assert BaoStockBarProvider._to_baostock_symbol("sz.000001") == "sz.000001"
    assert BaoStockBarProvider._to_baostock_symbol("sh.600000") == "sh.600000"


@pytest.mark.parametrize(
    ("adjust", "expected"),
    [
        (None, "3"),
        ("", "3"),
        ("none", "3"),
        ("raw", "3"),
        ("qfq", "2"),
        ("front", "2"),
        ("hfq", "1"),
        ("back", "1"),
    ],
)
def test_baostock_provider_adjust_mapping(
    adjust: str | None,
    expected: str,
) -> None:
    assert BaoStockBarProvider._normalize_adjust(adjust) == expected


def test_baostock_provider_rejects_unknown_adjust() -> None:
    with pytest.raises(ValueError):
        BaoStockBarProvider._normalize_adjust("bad_adjust")


def test_baostock_provider_query_error_raises() -> None:
    client = FakeFailingQueryClient()
    provider = BaoStockBarProvider(baostock_client=client)

    with pytest.raises(BaoStockQueryError):
        provider.get_bars(
            symbol="000001.SZ",
            frequency="1d",
            start="2024-01-01",
            end="2024-01-31",
        )


def test_baostock_provider_login_error_raises() -> None:
    client = FakeFailingLoginClient()
    provider = BaoStockBarProvider(baostock_client=client)

    with pytest.raises(BaoStockQueryError):
        provider.get_bars(
            symbol="000001.SZ",
            frequency="1d",
            start="2024-01-01",
            end="2024-01-31",
        )


def test_baostock_provider_can_disable_auto_login() -> None:
    client = FakeBaoStockClient()
    provider = BaoStockBarProvider(
        baostock_client=client,
        auto_login=False,
    )

    df = provider.get_bars(
        symbol="000001.SZ",
        frequency="1d",
        start="2024-01-01",
        end="2024-01-31",
    )

    assert len(df) == 2
    assert client.login_called == 0
    assert client.logout_called == 0
