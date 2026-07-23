# tests/test_bar_provider_health.py
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from src.providers.bar_provider_health import (
    BarProviderHealthRegistry,
    BarProviderHealthState,
)


def test_initial_state_is_healthy() -> None:
    registry = BarProviderHealthRegistry()
    state = registry.get_state("test_provider", "1d")

    assert state.status == "healthy"
    assert state.success_count == 0
    assert state.failure_count == 0
    assert state.consecutive_failures == 0
    assert registry.is_available("test_provider", "1d") is True


def test_record_success_resets_failures() -> None:
    registry = BarProviderHealthRegistry(failure_threshold=3)
    registry.record_failure("p", "1d")
    registry.record_failure("p", "1d")

    state = registry.get_state("p", "1d")
    assert state.consecutive_failures == 2

    registry.record_success("p", "1d")

    state = registry.get_state("p", "1d")
    assert state.consecutive_failures == 0
    assert state.status == "healthy"
    assert state.success_count == 1
    assert registry.is_available("p", "1d") is True


def test_record_failure_increments_counter() -> None:
    registry = BarProviderHealthRegistry(failure_threshold=3)

    registry.record_failure("p", "1d")
    state = registry.get_state("p", "1d")
    assert state.consecutive_failures == 1
    assert state.status == "degraded"

    registry.record_failure("p", "1d")
    state = registry.get_state("p", "1d")
    assert state.consecutive_failures == 2
    assert state.status == "degraded"


def test_failure_threshold_triggers_cooldown() -> None:
    base_time = datetime(2024, 1, 1, tzinfo=timezone.utc)
    call_count = [0]

    def now_func():
        t = base_time + timedelta(seconds=call_count[0] * 10)
        call_count[0] += 1
        return t

    registry = BarProviderHealthRegistry(
        failure_threshold=3,
        cooldown_seconds=300,
        now_func=now_func,
    )

    registry.record_failure("p", "1d")
    registry.record_failure("p", "1d")
    registry.record_failure("p", "1d")

    state = registry.get_state("p", "1d")
    assert state.status == "cooldown"
    assert state.consecutive_failures == 3
    assert registry.is_available("p", "1d") is False


def test_cooldown_expires_after_timeout() -> None:
    base_time = datetime(2024, 1, 1, tzinfo=timezone.utc)
    call_count = [0]

    def now_func():
        t = base_time + timedelta(seconds=call_count[0] * 10)
        call_count[0] += 1
        return t

    registry = BarProviderHealthRegistry(
        failure_threshold=3,
        cooldown_seconds=300,
        now_func=now_func,
    )

    registry.record_failure("p", "1d")
    registry.record_failure("p", "1d")
    registry.record_failure("p", "1d")

    # Last failure at call_count=2 => base_time + 20s
    # cooldown_until = base_time + 20s + 300s = base_time + 320s
    state = registry.get_state("p", "1d")
    assert state.cooldown_until == base_time + timedelta(seconds=320)
    assert registry.is_available("p", "1d") is False

    # After 321s (past cooldown), should be available
    expired_time = base_time + timedelta(seconds=321)
    registry._now_func = lambda: expired_time
    assert registry.is_available("p", "1d") is True


def test_snapshot_returns_all_states() -> None:
    registry = BarProviderHealthRegistry()
    registry.record_success("p1", "1d")
    registry.record_failure("p2", "1w")

    snapshots = registry.snapshot()
    assert len(snapshots) == 2
    names = {s.provider_name for s in snapshots}
    assert names == {"p1", "p2"}


def test_case_insensitive_provider_name() -> None:
    registry = BarProviderHealthRegistry()
    registry.record_success("P1", "1d")
    state = registry.get_state("p1", "1d")
    assert state.success_count == 1


def test_case_insensitive_frequency() -> None:
    registry = BarProviderHealthRegistry()
    registry.record_success("p", "1D")
    state = registry.get_state("p", "1d")
    assert state.success_count == 1
