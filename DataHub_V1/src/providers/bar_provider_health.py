# src/providers/bar_provider_health.py
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable


NowFunc = Callable[[], datetime]


@dataclass
class BarProviderHealthState:
    provider_name: str
    frequency: str
    success_count: int = 0
    failure_count: int = 0
    consecutive_failures: int = 0
    last_success_at: datetime | None = None
    last_failure_at: datetime | None = None
    cooldown_until: datetime | None = None
    status: str = "healthy"

    @property
    def is_in_cooldown(self) -> bool:
        if self.cooldown_until is None:
            return False
        return datetime.now(timezone.utc) < self.cooldown_until


class BarProviderHealthRegistry:
    """
    In-memory health registry for BarProvider routing.

    Rule:
    1. Success resets consecutive_failures and cooldown.
    2. Failure increases consecutive_failures.
    3. consecutive_failures >= failure_threshold enters cooldown.
    4. Auto routing should skip providers in cooldown.
    5. Explicit source can still be called by router.
    """

    def __init__(
        self,
        *,
        failure_threshold: int = 3,
        cooldown_seconds: int = 300,
        now_func: NowFunc | None = None,
    ) -> None:
        if failure_threshold <= 0:
            raise ValueError("failure_threshold must be positive")

        if cooldown_seconds <= 0:
            raise ValueError("cooldown_seconds must be positive")

        self.failure_threshold = int(failure_threshold)
        self.cooldown_seconds = int(cooldown_seconds)
        self._now_func = now_func or self._utcnow
        self._states: dict[tuple[str, str], BarProviderHealthState] = {}

    def get_state(self, provider_name: str, frequency: str) -> BarProviderHealthState:
        key = self._key(provider_name, frequency)

        if key not in self._states:
            self._states[key] = BarProviderHealthState(
                provider_name=key[0],
                frequency=key[1],
            )

        return self._states[key]

    def is_available(self, provider_name: str, frequency: str) -> bool:
        state = self.get_state(provider_name, frequency)
        now = self._now()

        if state.cooldown_until is None:
            return True

        if now >= state.cooldown_until:
            state.cooldown_until = None
            state.status = "degraded" if state.consecutive_failures > 0 else "healthy"
            return True

        return False

    def record_success(self, provider_name: str, frequency: str) -> BarProviderHealthState:
        state = self.get_state(provider_name, frequency)
        now = self._now()

        state.success_count += 1
        state.consecutive_failures = 0
        state.last_success_at = now
        state.cooldown_until = None
        state.status = "healthy"

        return state

    def record_failure(self, provider_name: str, frequency: str) -> BarProviderHealthState:
        state = self.get_state(provider_name, frequency)
        now = self._now()

        state.failure_count += 1
        state.consecutive_failures += 1
        state.last_failure_at = now

        if state.consecutive_failures >= self.failure_threshold:
            state.cooldown_until = now + timedelta(seconds=self.cooldown_seconds)
            state.status = "cooldown"
        else:
            state.status = "degraded"

        return state

    def snapshot(self) -> list[BarProviderHealthState]:
        return list(self._states.values())

    @staticmethod
    def _normalize_provider_name(provider_name: str) -> str:
        return str(provider_name).strip().lower()

    @staticmethod
    def _normalize_frequency(frequency: str) -> str:
        return str(frequency).strip().lower()

    def _key(self, provider_name: str, frequency: str) -> tuple[str, str]:
        return (
            self._normalize_provider_name(provider_name),
            self._normalize_frequency(frequency),
        )

    def _now(self) -> datetime:
        now = self._now_func()

        if now.tzinfo is None:
            return now.replace(tzinfo=timezone.utc)

        return now.astimezone(timezone.utc)

    @staticmethod
    def _utcnow() -> datetime:
        return datetime.now(timezone.utc)
