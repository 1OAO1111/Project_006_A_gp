from __future__ import annotations

import os

import pytest

from src.providers.akshare_bar_provider import (
    AkShareBarProvider,
    AkShareBarProviderError,
)
from src.providers.bars_base import BarRequest


pytestmark = [
    pytest.mark.integration,
    pytest.mark.slow_integration,
]


def _online_enabled() -> bool:
    return os.environ.get("DATAHUB_RUN_AKSHARE_ONLINE") == "1"


@pytest.mark.skipif(
    not _online_enabled(),
    reason="Set DATAHUB_RUN_AKSHARE_ONLINE=1 to run AkShare online tests.",
)
def test_akshare_online_smoke_daily():
    provider = AkShareBarProvider()

    request = BarRequest(
        symbol="000001.SZ",
        frequency="1d",
        start="2024-01-01",
        end="2024-01-31",
    )

    try:
        df = provider.get_bars(request)
    except AkShareBarProviderError as exc:
        pytest.skip(f"AkShare online service unavailable or unstable: {exc}")

    assert not df.empty
    assert set(
        [
            "symbol",
            "datetime",
            "open",
            "high",
            "low",
            "close",
            "volume",
            "amount",
            "source",
        ]
    ).issubset(df.columns)

    assert df["symbol"].eq("000001.SZ").all()
    assert df["source"].eq("akshare").all()


@pytest.mark.skipif(
    not _online_enabled(),
    reason="Set DATAHUB_RUN_AKSHARE_ONLINE=1 to run AkShare online tests.",
)
@pytest.mark.parametrize(
    "frequency",
    [
        "1d",
        "1w",
        "1mo",
    ],
)
def test_akshare_online_smoke_supported_frequencies(frequency):
    provider = AkShareBarProvider()

    request = BarRequest(
        symbol="600000.SH",
        frequency=frequency,
        start="2024-01-01",
        end="2024-03-31",
    )

    try:
        df = provider.get_bars(request)
    except AkShareBarProviderError as exc:
        pytest.skip(f"AkShare online service unavailable or unstable: {exc}")

    assert not df.empty
    assert df["symbol"].eq("600000.SH").all()
    assert df["source"].eq("akshare").all()
