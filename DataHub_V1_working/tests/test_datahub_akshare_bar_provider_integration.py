# -*- coding: utf-8 -*-
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pandas as pd
import pytest

import src.datahub as datahub_module
from src.datahub import DataHub
from src.minute_bar_incremental import make_minute_bar_cache_key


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



def test_explicit_akshare_one_minute_uses_cache_loop(
    monkeypatch,
):
    router = FakeBarProviderRouter()

    hub = DataHub(
        enable_bar_provider_router=False,
        bar_provider_router=router,
    )

    calls = []

    def fake_get_minute_bars_v1(**kwargs):
        calls.append(kwargs)

        return pd.DataFrame(
            {
                "symbol": ["000001.SZ"],
                "datetime": [
                    pd.Timestamp(
                        "2026-07-17 09:31:00"
                    )
                ],
                "open": [10.0],
                "high": [10.1],
                "low": [9.9],
                "close": [10.05],
                "volume": [1000],
                "amount": [10050.0],
                "source": ["akshare"],
            }
        )

    monkeypatch.setattr(
        hub,
        "_get_minute_bars_v1",
        fake_get_minute_bars_v1,
    )

    result = hub.get_bars(
        symbol="000001.SZ",
        freq="1m",
        start="2026-07-17 09:31:00",
        end="2026-07-17 09:31:00",
        source="akshare",
        adjust="none",
    )

    assert len(calls) == 1
    assert calls[0]["frequency"] == "1m"
    assert calls[0]["source"] == "akshare"

    # 外层 get_bars 不能绕过缓存直接调用 router。
    assert router.calls == []

    assert len(result) == 1


def test_auto_minute_cache_reads_all_sources(
    monkeypatch,
):
    hub = DataHub()

    captured = {}

    def fake_read_bars(**kwargs):
        captured.update(kwargs)

        return pd.DataFrame(
            {
                "symbol": ["000001.SZ"],
                "market": ["SZ"],
                "datetime": [
                    pd.Timestamp(
                        "2026-07-17 09:31:00"
                    )
                ],
                "freq": ["1m"],
                "open": [10.0],
                "high": [10.1],
                "low": [9.9],
                "close": [10.05],
                "volume": [1000],
                "amount": [10050.0],
                "source": ["akshare"],
                "adjust": ["none"],
            }
        )

    monkeypatch.setattr(
        hub.storage,
        "read_bars",
        fake_read_bars,
    )

    key = make_minute_bar_cache_key(
        symbol="000001.SZ",
        frequency="1m",
        source="auto",
        adjust="none",
    )

    frame = hub._read_minute_bar_cache(
        key,
        pd.Timestamp(
            "2026-07-17 09:31:00"
        ),
        pd.Timestamp(
            "2026-07-17 09:31:00"
        ),
    )

    assert captured["source"] is None
    assert len(frame) == 1
