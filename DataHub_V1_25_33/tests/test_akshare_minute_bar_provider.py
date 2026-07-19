from __future__ import annotations

import pandas as pd
import pytest

from src.providers.akshare_bar_provider import (
    AKSHARE_BAR_PROVIDER_SOURCE,
    AkShareBarProvider,
    AkShareClientUnavailableError,
)
from src.providers.bars_base import BAR_OUTPUT_COLUMNS, BarRequest
from src.providers.errors import ProviderConnectionError, ProviderRequestError


class FakeAkShareMinuteClient:
    def __init__(
        self,
        dataframe: pd.DataFrame | None = None,
        error: Exception | None = None,
    ) -> None:
        self.dataframe = dataframe
        self.error = error
        self.calls: list[dict[str, str]] = []

    def stock_zh_a_hist_min_em(
        self,
        *,
        symbol: str,
        start_date: str,
        end_date: str,
        period: str,
        adjust: str = "",
    ) -> pd.DataFrame | None:
        self.calls.append(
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


def make_minute_dataframe() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "时间": "2024-01-02 09:30:00",
                "开盘": 10.00,
                "最高": 10.10,
                "最低": 9.98,
                "收盘": 10.05,
                "成交量": 1000,
                "成交额": 10050,
            },
            {
                "时间": "2024-01-02 09:35:00",
                "开盘": 10.05,
                "最高": 10.20,
                "最低": 10.01,
                "收盘": 10.15,
                "成交量": 1200,
                "成交额": 12180,
            },
            {
                "时间": "2024-01-02 09:40:00",
                "开盘": 10.15,
                "最高": 10.25,
                "最低": 10.10,
                "收盘": 10.20,
                "成交量": 1300,
                "成交额": 13260,
            },
        ]
    )


@pytest.mark.parametrize(
    ("frequency", "period"),
    [
        ("1m", "1"),
        ("5m", "5"),
        ("15m", "15"),
        ("30m", "30"),
        ("60m", "60"),
    ],
)
def test_minute_frequency_maps_to_akshare_period(
    frequency: str,
    period: str,
) -> None:
    client = FakeAkShareMinuteClient(make_minute_dataframe())
    provider = AkShareBarProvider(client=client)

    frame = provider.get_bars(
        symbol="000001.SZ",
        frequency=frequency,
        start="2024-01-02 09:30:00",
        end="2024-01-02 09:40:00",
    )

    assert list(frame.columns) == BAR_OUTPUT_COLUMNS
    assert frame["symbol"].eq("000001.SZ").all()
    assert frame["source"].eq(AKSHARE_BAR_PROVIDER_SOURCE).all()
    assert pd.api.types.is_datetime64_any_dtype(frame["datetime"])
    assert client.calls == [
        {
            "symbol": "000001",
            "start_date": "2024-01-02 09:30:00",
            "end_date": "2024-01-02 09:40:00",
            "period": period,
            "adjust": "",
        }
    ]


def test_five_minute_bars_support_qfq() -> None:
    client = FakeAkShareMinuteClient(make_minute_dataframe())
    provider = AkShareBarProvider(client=client)

    provider.get_bars(
        symbol="000001.SZ",
        frequency="5min",
        start="2024-01-02 09:30:00",
        end="2024-01-02 09:40:00",
        adjust="front",
    )

    assert client.calls[0]["period"] == "5"
    assert client.calls[0]["adjust"] == "qfq"


def test_one_minute_bars_reject_adjustment_before_network_call() -> None:
    client = FakeAkShareMinuteClient(make_minute_dataframe())
    provider = AkShareBarProvider(client=client)

    with pytest.raises(ProviderRequestError, match="1m bars do not support"):
        provider.get_bars(
            symbol="000001.SZ",
            frequency="1m",
            start="2024-01-02 09:30:00",
            end="2024-01-02 09:40:00",
            adjust="qfq",
        )

    assert client.calls == []


def test_minute_bars_are_filtered_to_exact_request_range() -> None:
    client = FakeAkShareMinuteClient(make_minute_dataframe())
    provider = AkShareBarProvider(client=client)

    frame = provider.get_bars(
        symbol="000001.SZ",
        frequency="5m",
        start="2024-01-02 09:35:00",
        end="2024-01-02 09:35:00",
    )

    assert len(frame) == 1
    assert frame.iloc[0]["datetime"] == pd.Timestamp("2024-01-02 09:35:00")


def test_minute_query_error_is_translated() -> None:
    client = FakeAkShareMinuteClient(error=RuntimeError("network down"))
    provider = AkShareBarProvider(client=client)

    with pytest.raises(ProviderConnectionError):
        provider.get_bars(
            symbol="000001.SZ",
            frequency="5m",
            start="2024-01-02 09:30:00",
            end="2024-01-02 09:40:00",
        )


def test_missing_minute_client_method_raises() -> None:
    class DailyOnlyClient:
        def stock_zh_a_hist(self, **kwargs):
            return pd.DataFrame()

    provider = AkShareBarProvider(client=DailyOnlyClient())

    with pytest.raises(AkShareClientUnavailableError):
        provider.get_bars(
            symbol="000001.SZ",
            frequency="5m",
            start="2024-01-02 09:30:00",
            end="2024-01-02 09:40:00",
        )


def test_router_normalizes_minute_alias_before_selection() -> None:
    from src.providers.bar_provider_router import BarProviderRouter

    provider = AkShareBarProvider(
        client=FakeAkShareMinuteClient(make_minute_dataframe())
    )
    router = BarProviderRouter([provider])

    selected = router.select_provider("5min", source="auto")

    assert selected is provider
    route = router.route("15min", source="auto")
    assert route.frequency == "15m"
    assert route.provider_name == "akshare"
