from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pandas as pd
import pytest

import src.datahub as datahub_module
from src.datahub import (
    BarProviderRouterNotConfiguredError,
    DataHub,
)


@dataclass
class FakeBarRequest:
    symbol: str
    frequency: str
    start: object | None = None
    end: object | None = None
    source: str = "auto"
    kwargs: dict[str, Any] | None = None


class FakeBarProviderRouter:
    def __init__(self):
        self.requests = []
        self.closed = False

    def get_bars(self, request):
        self.requests.append(request)

        return pd.DataFrame(
            [
                {
                    "symbol": request.symbol,
                    "datetime": pd.Timestamp("2024-01-02"),
                    "open": 10.0,
                    "high": 11.0,
                    "low": 9.0,
                    "close": 10.5,
                    "volume": 1000,
                    "amount": 10000,
                    "source": request.source,
                }
            ]
        )

    def close(self):
        self.closed = True


@pytest.fixture(autouse=True)
def patch_bar_request(monkeypatch):
    """
    只测试 DataHub -> ProviderRouter 的分流，不依赖真实 BarRequest 实现细节。
    """
    monkeypatch.setattr(datahub_module, "BarRequest", FakeBarRequest)


def test_get_bars_source_baostock_uses_provider_router_when_enabled():
    router = FakeBarProviderRouter()

    h = DataHub(
        bar_provider_router=router,
        enable_bar_provider_router=True,
    )

    try:
        df = h.get_bars(
            "000001.SZ",
            "1d",
            "2024-01-01",
            "2024-01-31",
            source="baostock",
        )

        assert len(router.requests) == 1

        request = router.requests[0]
        assert request.symbol == "000001.SZ"
        assert request.frequency == "1d"
        assert request.start == "2024-01-01"
        assert request.end == "2024-01-31"
        assert request.source == "baostock"

        assert len(df) == 1
        assert df.iloc[0]["symbol"] == "000001.SZ"
        assert df.iloc[0]["source"] == "baostock"
    finally:
        h.close()


def test_get_bars_source_baostock_normalizes_case_and_spaces():
    router = FakeBarProviderRouter()

    h = DataHub(
        bar_provider_router=router,
        enable_bar_provider_router=True,
    )

    try:
        df = h.get_bars(
            "000001.SZ",
            "1d",
            "2024-01-01",
            "2024-01-31",
            source=" BaoStock ",
        )

        assert len(router.requests) == 1
        assert router.requests[0].source == "baostock"
        assert df.iloc[0]["source"] == "baostock"
    finally:
        h.close()


def test_get_bars_source_baostock_requires_router_configured():
    h = DataHub()

    try:
        with pytest.raises(BarProviderRouterNotConfiguredError):
            h.get_bars(
                "000001.SZ",
                "1d",
                "2024-01-01",
                "2024-01-31",
                source="baostock",
            )
    finally:
        h.close()


def test_get_bars_source_baostock_works_without_feature_flag():
    router = FakeBarProviderRouter()

    h = DataHub(bar_provider_router=router)

    try:
        df = h.get_bars(
            "000001.SZ",
            "1d",
            "2024-01-01",
            "2024-01-31",
            source="baostock",
        )

        assert len(router.requests) == 1
        assert router.requests[0].source == "baostock"
        assert len(df) == 1
    finally:
        h.close()


def test_provider_kwargs_are_passed_to_bar_request():
    router = FakeBarProviderRouter()

    h = DataHub(
        bar_provider_router=router,
        enable_bar_provider_router=True,
    )

    try:
        h.get_bars(
            "000001.SZ",
            "1d",
            "2024-01-01",
            "2024-01-31",
            source="baostock",
            adjust="qfq",
        )

        assert len(router.requests) == 1
        assert router.requests[0].kwargs == {"adjust": "qfq"}
    finally:
        h.close()


def test_source_auto_is_not_explicit_provider_router_source():
    h = DataHub()

    try:
        assert h._is_explicit_bar_provider_router_source("auto") is False
        assert h._is_explicit_bar_provider_router_source(None) is False
        assert h._is_auto_bar_provider_router_source("auto") is True
        assert h._is_auto_bar_provider_router_source(None) is True
    finally:
        h.close()


def test_other_sources_are_not_explicit_provider_router_sources():
    h = DataHub()

    try:
        assert h._is_explicit_bar_provider_router_source("akshare") is True
        assert h._is_explicit_bar_provider_router_source("tdx") is False
        assert h._is_explicit_bar_provider_router_source("existing") is False
    finally:
        h.close()


def test_get_bars_source_baostock_closes_router_on_datahub_close():
    router = FakeBarProviderRouter()

    h = DataHub(
        bar_provider_router=router,
        enable_bar_provider_router=True,
    )

    assert router.closed is False

    h.close()

    assert router.closed is True
