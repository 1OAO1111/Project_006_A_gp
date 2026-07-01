# -*- coding: utf-8 -*-
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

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
    adjust: str | None = None
    kwargs: dict[str, Any] | None = None


class FakeBarProviderRouter:
    def __init__(self):
        self.calls = []

    def get_bars(self, request):
        self.calls.append(request)
        return pd.DataFrame(
            {
                "symbol": [request.symbol],
                "datetime": [pd.Timestamp("2024-01-02")],
                "open": [10.0],
                "high": [11.0],
                "low": [9.5],
                "close": [10.5],
                "volume": [1000000.0],
                "amount": [10500000.0],
                "source": [getattr(request, "source", "unknown")],
            }
        )


@pytest.fixture(autouse=True)
def patch_bar_request(monkeypatch):
    monkeypatch.setattr(datahub_module, "BarRequest", FakeBarRequest)


def test_datahub_explicit_akshare_source_uses_provider_router_even_when_feature_flag_disabled():
    router = FakeBarProviderRouter()

    h = DataHub(
        enable_bar_provider_router=False,
        bar_provider_router=router,
    )

    df = h.get_bars(
        "000001.SZ",
        "1d",
        "2024-01-01",
        "2024-01-31",
        source="akshare",
    )

    assert len(router.calls) == 1
    assert router.calls[0].source == "akshare"

    assert len(df) == 1
    assert df.iloc[0]["symbol"] == "000001.SZ"
    assert df.iloc[0]["source"] == "akshare"


def test_datahub_auto_source_still_uses_legacy_when_feature_flag_disabled(monkeypatch):
    router = FakeBarProviderRouter()

    h = DataHub(
        enable_bar_provider_router=False,
        bar_provider_router=router,
    )

    legacy_called = {"value": False}

    def fake_legacy(**kwargs):
        legacy_called["value"] = True
        return pd.DataFrame(
            {
                "symbol": [kwargs.get("symbol", "")],
                "datetime": [pd.Timestamp("2024-01-02")],
                "open": [10.0],
                "high": [11.0],
                "low": [9.5],
                "close": [10.5],
                "volume": [1000000.0],
                "amount": [10500000.0],
                "source": ["legacy"],
            }
        )

    monkeypatch.setattr(h, "_get_bars_legacy", fake_legacy)

    df = h.get_bars(
        "000001.SZ",
        "1d",
        "2024-01-01",
        "2024-01-31",
        source="auto",
    )

    assert legacy_called["value"] is True
    assert len(router.calls) == 0
    assert df.iloc[0]["source"] == "legacy"


def test_datahub_auto_source_uses_provider_router_when_feature_flag_enabled():
    router = FakeBarProviderRouter()

    h = DataHub(
        enable_bar_provider_router=True,
        bar_provider_router=router,
    )

    df = h.get_bars(
        "000001.SZ",
        "1d",
        "2024-01-01",
        "2024-01-31",
        source="auto",
    )

    assert len(router.calls) == 1
    assert df.iloc[0]["source"] == "auto"


def test_datahub_explicit_akshare_source_is_case_insensitive():
    router = FakeBarProviderRouter()

    h = DataHub(
        enable_bar_provider_router=False,
        bar_provider_router=router,
    )

    df = h.get_bars(
        "000001.SZ",
        "1d",
        "2024-01-01",
        "2024-01-31",
        source="AkShare",
    )

    assert len(router.calls) == 1
    assert router.calls[0].source == "akshare"
    assert df.iloc[0]["source"] == "akshare"
