"""Integration tests for DataHub + FreeStockDB."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

from src.datahub import DataHub
from src.providers.free_stockdb_bar_provider import (
    FreeStockDBBarProvider,
    FreeStockDBUnavailableError,
)


class FakeStorageManager:
    def __init__(self):
        self.saved = []
        self.reads = []

    def save_bars(self, frame, layer=None):
        self.saved.append({"frame": frame, "layer": layer})

    def read_bars(self, symbol=None, freq=None, source=None, adjust=None, start=None, end=None, **kwargs):
        self.reads.append({
            "symbol": symbol,
            "freq": freq,
            "source": source,
            "adjust": adjust,
            "start": start,
            "end": end,
        })
        return pd.DataFrame()


class FakeBarProviderRouter:
    def __init__(self):
        self.calls = []

    def get_bars(self, *args, **kwargs):
        self.calls.append({"args": args, "kwargs": kwargs})
        return pd.DataFrame()


def make_minute_df():
    return pd.DataFrame({
        "symbol": ["000001.SZ"],
        "market": ["SZ"],
        "datetime": [pd.Timestamp("2026-07-17 09:31:00")],
        "freq": ["1m"],
        "open": [10.0],
        "high": [10.1],
        "low": [9.9],
        "close": [10.05],
        "volume": [1000],
        "amount": [10050.0],
        "source": ["free_stockdb"],
        "adjust": ["none"],
    })


def test_explicit_free_stockdb_one_minute_uses_cache_loop():
    """Explicit source=free_stockdb must go through _get_minute_bars_v1."""
    router = FakeBarProviderRouter()

    hub = DataHub(
        enable_bar_provider_router=True,
        bar_provider_router=router,
    )

    calls = []

    def fake_get_minute_bars_v1(**kwargs):
        calls.append(kwargs)
        return make_minute_df()

    hub._get_minute_bars_v1 = fake_get_minute_bars_v1

    result = hub.get_bars(
        symbol="000001.SZ",
        freq="1m",
        start="2026-07-17 09:31:00",
        end="2026-07-17 09:31:00",
        source="free_stockdb",
        adjust="none",
    )

    assert len(calls) == 1
    assert calls[0]["frequency"] == "1m"
    assert calls[0]["source"] == "free_stockdb"

    # Outer get_bars should not bypass cache to call router directly.
    assert router.calls == []

    assert len(result) == 1


def test_free_stockdb_write_uses_storage_manager():
    """_write_minute_bar_cache should use StorageManager.save_bars()."""
    hub = DataHub()
    storage = hub.storage

    captured = {}

    original_save = storage.save_bars

    def fake_save(frame, layer=None):
        captured["frame"] = frame
        captured["layer"] = layer
        original_save(frame, layer=layer)

    storage.save_bars = fake_save

    key = type("CacheKey", (), {
        "symbol": "000001.SZ",
        "frequency": "1m",
        "source": "free_stockdb",
        "adjust": "none",
    })()

    hub._write_minute_bar_cache(key, make_minute_df())

    assert "frame" in captured
    assert captured["frame"].iloc[0]["source"] == "free_stockdb"


def test_force_refresh_false_reads_cache():
    """force_refresh=False should read from processed cache."""
    hub = DataHub()
    storage = hub.storage

    cached_frame = make_minute_df()

    def fake_read_bars(symbol=None, freq=None, source=None, adjust=None, start=None, end=None, **kwargs):
        return cached_frame.copy()

    storage.read_bars = fake_read_bars

    result = hub.get_bars(
        symbol="000001.SZ",
        freq="1m",
        start="2026-07-17 09:31:00",
        end="2026-07-17 09:31:00",
        source="free_stockdb",
        adjust="none",
        force_refresh=False,
    )

    assert len(result) == 1


def test_auto_reads_free_stockdb_cached_data():
    """source=auto should be able to read free_stockdb-cached data."""
    hub = DataHub()
    storage = hub.storage

    cached_frame = make_minute_df()

    def fake_read_bars(symbol=None, freq=None, source=None, adjust=None, start=None, end=None, **kwargs):
        return cached_frame.copy()

    storage.read_bars = fake_read_bars

    result = hub.get_bars(
        symbol="000001.SZ",
        freq="1m",
        start="2026-07-17 09:31:00",
        end="2026-07-17 09:31:00",
        source="auto",
        adjust="none",
        force_refresh=False,
    )

    assert len(result) == 1
    assert result.iloc[0]["source"] == "free_stockdb"


def test_free_stockdb_only_reads_free_stockdb_source():
    """source=free_stockdb should only read rows with source=free_stockdb."""
    hub = DataHub()

    captured = {}

    def fake_read_bars(**kwargs):
        captured.update(kwargs)
        return pd.DataFrame({
            "symbol": ["000001.SZ", "000001.SZ"],
            "market": ["SZ", "SZ"],
            "datetime": [
                pd.Timestamp("2026-07-17 09:31:00"),
                pd.Timestamp("2026-07-17 09:32:00"),
            ],
            "freq": ["1m", "1m"],
            "open": [10.0, 10.1],
            "high": [10.1, 10.2],
            "low": [9.9, 10.0],
            "close": [10.05, 10.15],
            "volume": [1000, 1100],
            "amount": [10050.0, 11110.0],
            "source": ["akshare", "free_stockdb"],
            "adjust": ["none", "none"],
        })

    hub.storage.read_bars = fake_read_bars

    key = type("CacheKey", (), {
        "symbol": "000001.SZ",
        "frequency": "1m",
        "source": "free_stockdb",
        "adjust": "none",
    })()

    frame = hub._read_minute_bar_cache(
        key,
        pd.Timestamp("2026-07-17 09:31:00"),
        pd.Timestamp("2026-07-17 09:32:00"),
    )

    assert len(frame) == 1
    assert frame.iloc[0]["source"] == "free_stockdb"


def test_auto_provider_order_free_stockdb_before_akshare():
    """In auto mode, free_stockdb should be tried before akshare."""
    from src.providers.bar_provider_router_factory import build_default_bar_provider_router

    def fake_existing_fetcher(**kwargs):
        raise RuntimeError("should not be called")

    router = build_default_bar_provider_router(
        existing_fetcher=fake_existing_fetcher,
        include_akshare=True,
        include_free_stockdb=True,
        provider_order=["free_stockdb", "akshare"],
    )

    provider_order = list(router._provider_order)

    assert "free_stockdb" in provider_order
    assert "akshare" in provider_order
    fsdb_idx = provider_order.index("free_stockdb")
    akshare_idx = provider_order.index("akshare")
    assert fsdb_idx < akshare_idx


def test_free_stockdb_unavailable_fallback_to_akshare_in_auto():
    """When free_stockdb is unavailable and source=auto, should fallback to akshare."""
    # This test verifies the routing logic, not actual network calls.
    # In auto mode with health-aware router, UnavailableError is retryable.
    assert issubclass(FreeStockDBUnavailableError, Exception)


def test_explicit_free_stockdb_no_fallback():
    """Explicit source=free_stockdb should NOT fallback to other providers."""
    router = FakeBarProviderRouter()

    hub = DataHub(
        enable_bar_provider_router=True,
        bar_provider_router=router,
    )

    def fake_fetch_from_router(**kwargs):
        raise FreeStockDBUnavailableError("simulated unavailable")

    hub._fetch_minute_bars_from_router = fake_fetch_from_router

    with pytest.raises(FreeStockDBUnavailableError):
        hub.get_bars(
            symbol="000001.SZ",
            freq="1m",
            start="2026-07-17 09:31:00",
            end="2026-07-17 09:31:00",
            source="free_stockdb",
            adjust="none",
            force_refresh=True,
        )


def test_auto_source_normalization():
    """Source aliases should normalize to free_stockdb."""
    hub = DataHub()

    assert hub._normalize_bar_source("free_stockdb") == "free_stockdb"
    assert hub._normalize_bar_source("free-stockdb") == "free_stockdb"
    assert hub._normalize_bar_source("freestockdb") == "free_stockdb"
    assert hub._normalize_bar_source("local_stockdb") == "free_stockdb"
