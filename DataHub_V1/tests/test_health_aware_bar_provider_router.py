# tests/test_health_aware_bar_provider_router.py
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest

from src.providers.bar_provider_health import BarProviderHealthRegistry
from src.providers.bar_provider_router import NoBarProviderAvailableError
from src.providers.bars_base import BarProvider, BarRequest
from src.providers.health_aware_bar_provider_router import (
    AllBarProvidersFailedError,
    HealthAwareBarProviderRouter,
)


class MutableClock:
    def __init__(self) -> None:
        self.now = datetime(2026, 1, 1, 9, 30, tzinfo=timezone.utc)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: int) -> None:
        self.now = self.now + timedelta(seconds=seconds)


class PrimaryProvider(BarProvider):
    name = "primary"
    supported_frequencies = {"1d"}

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


class BackupProvider(BarProvider):
    name = "backup"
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


class FailingPrimaryProvider(BarProvider):
    name = "primary"
    supported_frequencies = {"1d"}

    def _get_bars(self, request: BarRequest) -> pd.DataFrame:
        raise RuntimeError("primary failed")


class FailingBackupProvider(BarProvider):
    name = "backup"
    supported_frequencies = {"1d"}

    def _get_bars(self, request: BarRequest) -> pd.DataFrame:
        raise RuntimeError("backup failed")


def test_auto_uses_primary_when_healthy() -> None:
    router = HealthAwareBarProviderRouter(
        [
            PrimaryProvider(),
            BackupProvider(),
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
    assert df.loc[0, "source"] == "primary"
    assert df.loc[0, "datetime"] == pd.Timestamp("2024-01-02")


def test_auto_fallback_to_backup_when_primary_fails() -> None:
    clock = MutableClock()
    health = BarProviderHealthRegistry(now_func=clock)
    router = HealthAwareBarProviderRouter(
        [
            FailingPrimaryProvider(),
            BackupProvider(),
        ],
        health=health,
    )

    df = router.get_bars(
        symbol="000001.SZ",
        frequency="1d",
        start="2024-01-01",
        end="2024-01-31",
        source="auto",
    )

    assert len(df) == 1
    assert df.loc[0, "source"] == "backup"
    assert df.loc[0, "datetime"] == pd.Timestamp("2024-01-03")


def test_all_providers_fail_raises_error() -> None:
    clock = MutableClock()
    health = BarProviderHealthRegistry(now_func=clock)
    router = HealthAwareBarProviderRouter(
        [
            FailingPrimaryProvider(),
            FailingBackupProvider(),
        ],
        health=health,
    )

    with pytest.raises(AllBarProvidersFailedError):
        router.get_bars(
            symbol="000001.SZ",
            frequency="1d",
            start="2024-01-01",
            end="2024-01-31",
        )


def test_explicit_source_calls_named_provider_directly() -> None:
    router = HealthAwareBarProviderRouter(
        [
            PrimaryProvider(),
            BackupProvider(),
        ]
    )

    df = router.get_bars(
        symbol="000001.SZ",
        frequency="1d",
        start="2024-01-01",
        end="2024-01-31",
        source="backup",
    )

    assert len(df) == 1
    assert df.loc[0, "source"] == "backup"


def test_health_records_success() -> None:
    clock = MutableClock()
    health = BarProviderHealthRegistry(now_func=clock)
    router = HealthAwareBarProviderRouter(
        [PrimaryProvider()],
        health=health,
    )

    router.get_bars(
        symbol="000001.SZ",
        frequency="1d",
        start="2024-01-01",
        end="2024-01-31",
    )

    state = health.get_state("primary", "1d")
    assert state.success_count == 1
    assert state.consecutive_failures == 0


def test_health_records_failure_on_error() -> None:
    clock = MutableClock()
    health = BarProviderHealthRegistry(now_func=clock)
    router = HealthAwareBarProviderRouter(
        [FailingPrimaryProvider()],
        health=health,
    )

    with pytest.raises(AllBarProvidersFailedError):
        router.get_bars(
            symbol="000001.SZ",
            frequency="1d",
            start="2024-01-01",
            end="2024-01-31",
        )

    state = health.get_state("primary", "1d")
    assert state.failure_count == 1
    assert state.consecutive_failures == 1


def test_auto_skips_provider_in_cooldown() -> None:
    clock = MutableClock()
    health = BarProviderHealthRegistry(
        failure_threshold=3,
        cooldown_seconds=300,
        now_func=clock,
    )

    for _ in range(3):
        health.record_failure("primary", "1d")

    router = HealthAwareBarProviderRouter(
        [
            PrimaryProvider(),
            BackupProvider(),
        ],
        health=health,
    )

    df = router.get_bars(
        symbol="000001.SZ",
        frequency="1d",
        start="2024-01-01",
        end="2024-01-31",
        source="auto",
    )

    assert len(df) == 1
    assert df.loc[0, "source"] == "backup"

    primary_state = health.get_state("primary", "1d")
    backup_state = health.get_state("backup", "1d")

    assert primary_state.status == "cooldown"
    assert backup_state.success_count == 1


def test_auto_falls_back_when_primary_fails() -> None:
    router = HealthAwareBarProviderRouter(
        [
            FailingPrimaryProvider(),
            BackupProvider(),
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
    assert df.loc[0, "source"] == "backup"

    primary_state = router.health.get_state("primary", "1d")
    backup_state = router.health.get_state("backup", "1d")

    assert primary_state.failure_count == 1
    assert primary_state.consecutive_failures == 1
    assert primary_state.status == "degraded"

    assert backup_state.success_count == 1
    assert backup_state.status == "healthy"


def test_repeated_primary_failures_enter_cooldown() -> None:
    clock = MutableClock()
    health = BarProviderHealthRegistry(
        failure_threshold=3,
        cooldown_seconds=300,
        now_func=clock,
    )

    router = HealthAwareBarProviderRouter(
        [
            FailingPrimaryProvider(),
            BackupProvider(),
        ],
        health=health,
    )

    for _ in range(3):
        df = router.get_bars(
            symbol="000001.SZ",
            frequency="1d",
            start="2024-01-01",
            end="2024-01-31",
            source="auto",
        )
        assert df.loc[0, "source"] == "backup"

    primary_state = health.get_state("primary", "1d")

    assert primary_state.failure_count == 3
    assert primary_state.consecutive_failures == 3
    assert primary_state.status == "cooldown"
    assert primary_state.cooldown_until is not None

    df = router.get_bars(
        symbol="000001.SZ",
        frequency="1d",
        start="2024-01-01",
        end="2024-01-31",
        source="auto",
    )

    assert df.loc[0, "source"] == "backup"

    # primary was skipped, so failure_count should not increase.
    assert health.get_state("primary", "1d").failure_count == 3


def test_cooldown_expires_and_primary_is_available_again() -> None:
    clock = MutableClock()
    health = BarProviderHealthRegistry(
        failure_threshold=3,
        cooldown_seconds=300,
        now_func=clock,
    )

    for _ in range(3):
        health.record_failure("primary", "1d")

    assert health.is_available("primary", "1d") is False

    clock.advance(301)

    assert health.is_available("primary", "1d") is True

    router = HealthAwareBarProviderRouter(
        [
            PrimaryProvider(),
            BackupProvider(),
        ],
        health=health,
    )

    df = router.get_bars(
        symbol="000001.SZ",
        frequency="1d",
        start="2024-01-01",
        end="2024-01-31",
        source="auto",
    )

    assert df.loc[0, "source"] == "primary"

    primary_state = health.get_state("primary", "1d")
    assert primary_state.status == "healthy"
    assert primary_state.consecutive_failures == 0


def test_explicit_source_ignores_cooldown() -> None:
    health = BarProviderHealthRegistry(
        failure_threshold=3,
        cooldown_seconds=300,
    )

    for _ in range(3):
        health.record_failure("primary", "1d")

    assert health.is_available("primary", "1d") is False

    router = HealthAwareBarProviderRouter(
        [
            PrimaryProvider(),
            BackupProvider(),
        ],
        health=health,
    )

    # Explicit source should bypass cooldown and call primary directly
    df = router.get_bars(
        symbol="000001.SZ",
        frequency="1d",
        start="2024-01-01",
        end="2024-01-31",
        source="primary",
    )

    assert len(df) == 1
    assert df.loc[0, "source"] == "primary"

    # Success should reset health state
    primary_state = health.get_state("primary", "1d")
    assert primary_state.success_count == 1
    assert primary_state.consecutive_failures == 0
    assert primary_state.status == "healthy"


def test_no_healthy_provider_raises() -> None:
    health = BarProviderHealthRegistry(
        failure_threshold=1,
        cooldown_seconds=300,
    )

    health.record_failure("primary", "1d")
    health.record_failure("backup", "1d")

    router = HealthAwareBarProviderRouter(
        [
            PrimaryProvider(),
            BackupProvider(),
        ],
        health=health,
    )

    with pytest.raises(NoBarProviderAvailableError):
        router.get_bars(
            symbol="000001.SZ",
            frequency="1d",
            start="2024-01-01",
            end="2024-01-31",
            source="auto",
        )


def test_all_auto_providers_failed_raises() -> None:
    router = HealthAwareBarProviderRouter(
        [
            FailingPrimaryProvider(),
            FailingBackupProvider(),
        ]
    )

    with pytest.raises(AllBarProvidersFailedError):
        router.get_bars(
            symbol="000001.SZ",
            frequency="1d",
            start="2024-01-01",
            end="2024-01-31",
            source="auto",
        )

    assert router.health.get_state("primary", "1d").failure_count == 1
    assert router.health.get_state("backup", "1d").failure_count == 1
