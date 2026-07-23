# tests/test_bar_provider_router.py
from __future__ import annotations

import pandas as pd
import pytest

from src.providers.bars_base import (
    BarProvider,
    BarRequest,
    UnsupportedBarFrequencyError,
)
from src.providers.bar_provider_router import (
    BarProviderRouter,
    DuplicateBarProviderError,
    NoBarProviderAvailableError,
    UnknownBarProviderError,
)


class DailyPrimaryProvider(BarProvider):
    name = "daily_primary"
    supported_frequencies = {"1d", "1w", "1mo"}

    def _get_bars(self, request: BarRequest) -> pd.DataFrame:
        return pd.DataFrame(
            [
                {
                    "symbol": request.symbol,
                    "datetime": "2024-01-02",
                    "open": 10,
                    "high": 11,
                    "low": 9,
                    "close": 10.5,
                    "volume": 1000,
                    "amount": 20000,
                    "source": self.name,
                }
            ]
        )


class DailyBackupProvider(BarProvider):
    name = "daily_backup"
    supported_frequencies = {"1d"}

    def _get_bars(self, request: BarRequest) -> pd.DataFrame:
        return pd.DataFrame(
            [
                {
                    "symbol": request.symbol,
                    "datetime": "2024-01-03",
                    "open": 20,
                    "high": 21,
                    "low": 19,
                    "close": 20.5,
                    "volume": 2000,
                    "amount": 30000,
                    "source": self.name,
                }
            ]
        )


class MinuteProvider(BarProvider):
    name = "minute_provider"
    supported_frequencies = {"5m"}

    def _get_bars(self, request: BarRequest) -> pd.DataFrame:
        return pd.DataFrame(
            [
                {
                    "symbol": request.symbol,
                    "datetime": "2024-01-02 09:35:00",
                    "open": 10,
                    "high": 11,
                    "low": 9,
                    "close": 10.5,
                    "volume": 1000,
                    "amount": 20000,
                    "source": self.name,
                }
            ]
        )


class DuplicateNameProvider(BarProvider):
    name = "daily_primary"
    supported_frequencies = {"1d"}

    def _get_bars(self, request: BarRequest) -> pd.DataFrame:
        return pd.DataFrame()


def test_router_keeps_registration_order() -> None:
    router = BarProviderRouter(
        [
            DailyPrimaryProvider(),
            DailyBackupProvider(),
            MinuteProvider(),
        ]
    )

    assert router.names() == [
        "daily_primary",
        "daily_backup",
        "minute_provider",
    ]


def test_router_can_override_provider_order() -> None:
    router = BarProviderRouter(
        [
            DailyPrimaryProvider(),
            DailyBackupProvider(),
            MinuteProvider(),
        ],
        provider_order=["daily_backup", "daily_primary"],
    )

    assert router.names() == [
        "daily_backup",
        "daily_primary",
        "minute_provider",
    ]


def test_auto_selects_first_supported_provider() -> None:
    router = BarProviderRouter(
        [
            DailyPrimaryProvider(),
            DailyBackupProvider(),
            MinuteProvider(),
        ]
    )

    provider = router.select_provider("1d", source="auto")

    assert provider.name == "daily_primary"


def test_auto_selects_by_custom_order() -> None:
    router = BarProviderRouter(
        [
            DailyPrimaryProvider(),
            DailyBackupProvider(),
            MinuteProvider(),
        ],
        provider_order=["daily_backup", "daily_primary"],
    )

    provider = router.select_provider("1d", source="auto")

    assert provider.name == "daily_backup"


def test_auto_selects_minute_provider_for_5m() -> None:
    router = BarProviderRouter(
        [
            DailyPrimaryProvider(),
            DailyBackupProvider(),
            MinuteProvider(),
        ]
    )

    provider = router.select_provider("5m", source="auto")

    assert provider.name == "minute_provider"


def test_explicit_source_selects_named_provider() -> None:
    router = BarProviderRouter(
        [
            DailyPrimaryProvider(),
            DailyBackupProvider(),
            MinuteProvider(),
        ]
    )

    provider = router.select_provider("1d", source="daily_backup")

    assert provider.name == "daily_backup"


def test_explicit_source_rejects_unsupported_frequency() -> None:
    router = BarProviderRouter(
        [
            DailyPrimaryProvider(),
            DailyBackupProvider(),
            MinuteProvider(),
        ]
    )

    with pytest.raises(UnsupportedBarFrequencyError):
        router.select_provider("1w", source="daily_backup")


def test_unknown_explicit_source_raises() -> None:
    router = BarProviderRouter(
        [
            DailyPrimaryProvider(),
            MinuteProvider(),
        ]
    )

    with pytest.raises(UnknownBarProviderError):
        router.select_provider("1d", source="missing_provider")


def test_no_available_provider_raises() -> None:
    router = BarProviderRouter(
        [
            DailyPrimaryProvider(),
            DailyBackupProvider(),
        ]
    )

    with pytest.raises(NoBarProviderAvailableError):
        router.select_provider("5m", source="auto")


def test_duplicate_provider_name_raises() -> None:
    with pytest.raises(DuplicateBarProviderError):
        BarProviderRouter(
            [
                DailyPrimaryProvider(),
                DuplicateNameProvider(),
            ]
        )


def test_route_returns_route_info() -> None:
    router = BarProviderRouter(
        [
            DailyPrimaryProvider(),
            DailyBackupProvider(),
            MinuteProvider(),
        ]
    )

    route = router.route("1d", source="auto")

    assert route.source == "auto"
    assert route.frequency == "1d"
    assert route.provider_name == "daily_primary"


def test_get_bars_uses_auto_selected_provider() -> None:
    router = BarProviderRouter(
        [
            DailyPrimaryProvider(),
            DailyBackupProvider(),
            MinuteProvider(),
        ]
    )

    df = router.get_bars(
        symbol="000001.SZ",
        frequency="1d",
        start="2024-01-01",
        end="2024-01-31",
        source="auto",
    )

    assert len(df) == 1
    assert df.loc[0, "source"] == "daily_primary"
    assert df.loc[0, "datetime"] == pd.Timestamp("2024-01-02")


def test_get_bars_uses_explicit_provider() -> None:
    router = BarProviderRouter(
        [
            DailyPrimaryProvider(),
            DailyBackupProvider(),
            MinuteProvider(),
        ]
    )

    df = router.get_bars(
        symbol="000001.SZ",
        frequency="1d",
        start="2024-01-01",
        end="2024-01-31",
        source="daily_backup",
    )

    assert len(df) == 1
    assert df.loc[0, "source"] == "daily_backup"
    assert df.loc[0, "datetime"] == pd.Timestamp("2024-01-03")


def test_none_source_is_treated_as_auto() -> None:
    router = BarProviderRouter(
        [
            DailyPrimaryProvider(),
            DailyBackupProvider(),
            MinuteProvider(),
        ]
    )

    provider = router.select_provider("1d", source=None)

    assert provider.name == "daily_primary"


def test_provider_order_with_unknown_name_raises() -> None:
    with pytest.raises(UnknownBarProviderError):
        BarProviderRouter(
            [
                DailyPrimaryProvider(),
                DailyBackupProvider(),
            ],
            provider_order=["missing_provider"],
        )
