from __future__ import annotations

import pandas as pd
import pytest

import src.providers.bar_provider_router_factory as factory_module
from src.providers.bar_provider_router_factory import (
    DEFAULT_AKSHARE_PROVIDER_NAME,
    build_default_bar_provider_router,
)
from src.providers.bars_base import BarProvider, BarRequest


class FakeExistingFetcher:
    def __init__(self):
        self.calls = []

    def __call__(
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
        self.calls.append(
            {
                "symbol": symbol,
                "frequency": frequency,
                "start": start,
                "end": end,
                "source": source,
            }
        )

        return pd.DataFrame(
            [
                {
                    "symbol": symbol,
                    "datetime": pd.Timestamp("2024-01-02"),
                    "open": 1.0,
                    "high": 2.0,
                    "low": 0.5,
                    "close": 1.5,
                    "volume": 100,
                    "amount": 1000,
                    "source": "existing",
                }
            ]
        )


class FakeAkShareProvider(BarProvider):
    name = "akshare"
    supported_frequencies = frozenset({"1d", "1w", "1mo"})

    def __init__(self):
        self.requests = []
        self.closed = False

    def supports_frequency(self, frequency):
        return frequency in {"1d", "1w", "1mo"}

    def get_bars(self, symbol, frequency, start, end, adjust=None):
        request = BarRequest(
            symbol=symbol,
            frequency=frequency,
            start=start,
            end=end,
            adjust=adjust,
        )
        self.requests.append(request)

        return pd.DataFrame(
            [
                {
                    "symbol": symbol,
                    "datetime": pd.Timestamp("2024-01-03"),
                    "open": 10.0,
                    "high": 11.0,
                    "low": 9.0,
                    "close": 10.5,
                    "volume": 1000,
                    "amount": 10000,
                    "source": "akshare",
                }
            ]
        )

    def _get_bars(self, request):
        return self.get_bars(
            request.symbol,
            request.frequency,
            request.start,
            request.end,
            adjust=request.adjust,
        )

    def close(self):
        self.closed = True


def test_factory_does_not_create_akshare_by_default(monkeypatch):
    def fail_if_created(*args, **kwargs):
        raise AssertionError(
            "AkShareBarProvider should not be created by default"
        )

    monkeypatch.setattr(
        factory_module, "AkShareBarProvider", fail_if_created
    )

    fetcher = FakeExistingFetcher()

    router = build_default_bar_provider_router(
        existing_fetcher=fetcher,
    )

    assert router is not None


def test_factory_can_register_akshare_with_explicit_provider_order():
    fetcher = FakeExistingFetcher()
    akshare_provider = FakeAkShareProvider()

    router = build_default_bar_provider_router(
        existing_fetcher=fetcher,
        akshare_provider=akshare_provider,
        provider_order=["akshare", "existing"],
    )

    request = BarRequest(
        symbol="000001.SZ",
        frequency="1d",
        start="2024-01-01",
        end="2024-01-31",
    )

    df = router.get_bars(
        symbol="000001.SZ",
        frequency="1d",
        start="2024-01-01",
        end="2024-01-31",
        source="akshare",
    )

    assert len(akshare_provider.requests) == 1
    assert akshare_provider.requests[0].symbol == "000001.SZ"
    # BarRequest has no source attribute; verify symbol instead

    assert len(df) == 1
    assert df.iloc[0]["source"] == "akshare"


def test_factory_can_register_akshare_with_include_flag():
    from src.providers.bar_provider_router_factory import BarProviderRouterFactoryConfig

    fetcher = FakeExistingFetcher()
    akshare_provider = FakeAkShareProvider()

    router = build_default_bar_provider_router(
        existing_fetcher=fetcher,
        akshare_provider=akshare_provider,
        config=BarProviderRouterFactoryConfig(
            include_akshare=True,
        ),
        provider_order=["akshare", "existing"],
    )

    request = BarRequest(
        symbol="600000.SH",
        frequency="1w",
        start="2024-01-01",
        end="2024-03-31",
    )

    df = router.get_bars(
        symbol="600000.SH",
        frequency="1w",
        start="2024-01-01",
        end="2024-03-31",
        source="akshare",
    )

    assert len(akshare_provider.requests) == 1
    assert akshare_provider.requests[0].symbol == "600000.SH"
    assert df.iloc[0]["source"] == "akshare"


def test_factory_unknown_provider_order_raises():
    fetcher = FakeExistingFetcher()

    with pytest.raises(ValueError):
        build_default_bar_provider_router(
            existing_fetcher=fetcher,
            provider_order=["unknown_provider", "existing"],
        )


def test_default_provider_order_does_not_include_akshare():
    assert "akshare" not in factory_module.DEFAULT_BAR_PROVIDER_ORDER


def test_factory_registers_akshare_when_provider_injected():
    """Verify that passing akshare_provider registers akshare provider."""
    import pandas as pd
    from src.providers.bars_base import BarProvider, BarRequest
    from src.providers.bar_provider_router_factory import build_default_bar_provider_router

    class FakeExistingFetcher:
        def __call__(self, **kwargs):
            return pd.DataFrame()

    class FakeAkShareProvider(BarProvider):
        name = "akshare"
        supported_frequencies = {"1d", "1w", "1mo"}

        def _get_bars(self, request):
            return pd.DataFrame(
                {
                    "symbol": [request.symbol],
                    "datetime": [pd.Timestamp("2024-01-02")],
                    "open": [10.0],
                    "high": [11.0],
                    "low": [9.0],
                    "close": [10.5],
                    "volume": [100.0],
                    "amount": [1000.0],
                    "source": ["akshare"],
                }
            )

    router = build_default_bar_provider_router(
        existing_fetcher=FakeExistingFetcher(),
        akshare_provider=FakeAkShareProvider(),
    )

    request = BarRequest(
        symbol="000001.SZ",
        frequency="1d",
        start="2024-01-01",
        end="2024-01-31",
    )

    df = router.get_bars(
        symbol="000001.SZ",
        frequency="1d",
        start="2024-01-01",
        end="2024-01-31",
        source="akshare",
    )

    assert not df.empty
    assert df.iloc[0]["source"] == "akshare"


def test_default_provider_order_does_not_include_akshare():
    assert "akshare" not in factory_module.DEFAULT_BAR_PROVIDER_ORDER


def test_constants_exported():
    assert factory_module.DEFAULT_AKSHARE_PROVIDER_NAME == "akshare"
