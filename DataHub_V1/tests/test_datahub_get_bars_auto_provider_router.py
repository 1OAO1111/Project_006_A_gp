from __future__ import annotations

from dataclasses import dataclass

import pandas as pd
import pytest

import src.datahub as datahub_module
from src.datahub import DataHub


@dataclass
class FakeBarRequest:
    symbol: str
    frequency: str
    start: object | None = None
    end: object | None = None
    source: str = "auto"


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


class DataHubWithLegacySpy(DataHub):
    def __init__(self, *args, legacy_result=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.legacy_calls = []
        self.legacy_result = legacy_result

    def _get_bars_legacy(
        self,
        symbol,
        frequency="1d",
        start=None,
        end=None,
        source="auto",
        force_refresh=False,
        update_latest=False,
        adjust=None,
    ):
        self.legacy_calls.append(
            {
                "symbol": symbol,
                "frequency": frequency,
                "start": start,
                "end": end,
                "source": source,
                "force_refresh": force_refresh,
                "update_latest": update_latest,
                "adjust": adjust,
            }
        )

        if self.legacy_result is not None:
            return self.legacy_result

        return pd.DataFrame(
            [
                {
                    "symbol": symbol,
                    "datetime": pd.Timestamp("2024-01-03"),
                    "open": 20.0,
                    "high": 21.0,
                    "low": 19.0,
                    "close": 20.5,
                    "volume": 2000,
                    "amount": 20000,
                    "source": source,
                }
            ]
        )


@pytest.fixture(autouse=True)
def patch_bar_request(monkeypatch):
    monkeypatch.setattr(datahub_module, "BarRequest", FakeBarRequest)


def test_get_bars_auto_uses_provider_router_when_enabled():
    router = FakeBarProviderRouter()

    h = DataHubWithLegacySpy(
        bar_provider_router=router,
        enable_bar_provider_router=True,
    )

    try:
        df = h.get_bars(
            "000001.SZ",
            "1d",
            "2024-01-01",
            "2024-01-31",
            source="auto",
        )

        assert len(router.requests) == 1
        assert h.legacy_calls == []

        request = router.requests[0]
        assert request.symbol == "000001.SZ"
        assert request.frequency == "1d"
        assert request.start == "2024-01-01"
        assert request.end == "2024-01-31"
        assert request.source == "auto"

        assert len(df) == 1
        assert df.iloc[0]["source"] == "auto"
    finally:
        h.close()


def test_get_bars_auto_uses_legacy_when_router_not_configured():
    h = DataHubWithLegacySpy()

    try:
        df = h.get_bars(
            "000001.SZ",
            "1d",
            "2024-01-01",
            "2024-01-31",
            source="auto",
        )

        assert len(h.legacy_calls) == 1
        assert h.legacy_calls[0]["source"] == "auto"
        assert len(df) == 1
        assert df.iloc[0]["source"] == "auto"
    finally:
        h.close()


def test_get_bars_auto_uses_legacy_when_router_configured_but_disabled():
    router = FakeBarProviderRouter()

    h = DataHubWithLegacySpy(bar_provider_router=router)

    try:
        df = h.get_bars(
            "000001.SZ",
            "1d",
            "2024-01-01",
            "2024-01-31",
            source="auto",
        )

        assert router.requests == []
        assert len(h.legacy_calls) == 1
        assert h.legacy_calls[0]["source"] == "auto"
        assert len(df) == 1
        assert df.iloc[0]["source"] == "auto"
    finally:
        h.close()


def test_get_bars_none_source_is_treated_as_auto():
    router = FakeBarProviderRouter()

    h = DataHubWithLegacySpy(
        bar_provider_router=router,
        enable_bar_provider_router=True,
    )

    try:
        df = h.get_bars(
            "000001.SZ",
            "1d",
            "2024-01-01",
            "2024-01-31",
            source=None,
        )

        assert len(router.requests) == 1
        assert router.requests[0].source == "auto"
        assert h.legacy_calls == []
        assert df.iloc[0]["source"] == "auto"
    finally:
        h.close()


def test_get_bars_explicit_akshare_uses_provider_router_when_router_enabled():
    """
    ??8.2 ???source="akshare" ?????ProviderRouter ???
    ??? feature flag ??????????????? ProviderRouter??
    """
    router = FakeBarProviderRouter()

    h = DataHubWithLegacySpy(
        bar_provider_router=router,
        enable_bar_provider_router=False,
    )

    try:
        df = h.get_bars(
            "000001.SZ",
            "1d",
            "2024-01-01",
            "2024-01-31",
            source="akshare",
        )

        # akshare is now an explicit provider router source
        assert len(router.requests) == 1
        assert router.requests[0].source == "akshare"
        assert len(h.legacy_calls) == 0
        assert len(df) == 1
        assert df.iloc[0]["source"] == "akshare"
    finally:
        h.close()


def test_force_refresh_and_update_latest_stay_on_legacy_when_router_disabled():
    h = DataHubWithLegacySpy()

    try:
        h.get_bars(
            "000001.SZ",
            "1d",
            "2024-01-01",
            "2024-01-31",
            source="auto",
            force_refresh=True,
            update_latest=True,
        )

        assert len(h.legacy_calls) == 1
        assert h.legacy_calls[0]["force_refresh"] is True
        assert h.legacy_calls[0]["update_latest"] is True
    finally:
        h.close()


def test_close_closes_auto_router():
    router = FakeBarProviderRouter()

    h = DataHubWithLegacySpy(
        bar_provider_router=router,
        enable_bar_provider_router=True,
    )

    assert router.closed is False

    h.close()

    assert router.closed is True
